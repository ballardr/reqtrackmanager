/**
 * Module: modules/context_strategy/OpenQuestionDetailPage
 *
 * A single Open Question's full detail: fields, branching lifecycle actions, attachments, comments, relationships and
 * owner assignment through a dedicated `RecordPrincipalField`. It mirrors `PainPointDetailPage.tsx`, since both are
 * project-scoped only, with a branching lifecycle and no version table, with two differences:
 *
 * 1. One path with one off-path end: `Open -> Investigating -> Completed` (`enums.OpenQuestionStatus`); `ABANDONED`
 *    is reachable from Open and Investigating through the shared Abandon dialog (a reason is required), and a
 *    withdrawn or abandoned question is restarted from the same menu. `investigate` is a plain click and `resolve`
 *    uses a `ConfirmDialog` with an optional comment (confirmation tiers: `docs/ux-style-guide.md`).
 * 2. Two roles gate the lifecycle: `open_question_owner` gates `investigate`, abandon, edit and end-state changes,
 *    and a separate `open_question_resolver` gates `resolve` alone. The page offers what the reader may do
 *    (`useRecordRights`: edit and resolve), with a padlock on a next step they may not make.
 *
 * Evidence upload is open to any project member and only removal is owner-gated:
 * `upload_project_open_question_file` requires `_require_open_question_view` (module enabled plus project membership),
 * not the manage role, and `is_locked` covers only the terminal states (`COMPLETED`, `WITHDRAWN`, `ABANDONED`).
 *
 * `owner` (a user, an organisation group or a project group) is assigned through `RecordPrincipalField`, not an
 * `OpenQuestionFormModal` field (see `types.ts` `OpenQuestionFieldValues`). The page loads the project's organisation
 * user list once and calls `projectOpenQuestionApi.update` with the current content fields plus the chosen `owner`.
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
import { projectOpenQuestionApi } from "./api";
import { OpenQuestionFormModal } from "./OpenQuestionFormModal";
import {
  OPEN_QUESTION_PRIORITY_LABEL, OPEN_QUESTION_STATUS_DESCRIPTION, OPEN_QUESTION_STATUS_LABEL, OPEN_QUESTION_STATUS_TONE, TERMINAL_LOCKED_REASON,
} from "./types";
import type { OpenQuestion, OpenQuestionComment, OpenQuestionFieldValues } from "./types";
import { RecordHeader } from "../../components/RecordHeader";
import { lifecycleSteps } from "../../components/lifecycleSteps";
import { useProjectLifecycle } from "../../hooks/useProjectLifecycle";
import { useRecordRights } from "../../hooks/useRecordRights";
import { useSkipSteps } from "../../components/useSkipSteps";
import { withLifecycleSkip } from "../../api/client";
import type { LifecyclePromote } from "../../components/LifecycleTrack";
import { Badge } from "../../components/Badge";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { DetailCard } from "../../components/DetailCard";
import { markdownPlainText } from "../../utils/markdownPlain";

/** The optional-comment completion action — mirrors `PainPointDetailPage.tsx`'s
 * `OptionalCommentAction`/`OPTIONAL_COMMENT_COPY` shape. */
type OptionalCommentAction = "resolve";

const OPTIONAL_COMMENT_COPY: Record<OptionalCommentAction, { title: string; body: string; confirmLabel: string }> = {
  resolve: {
    title: "Complete this Open Question?",
    body: "This ends its lifecycle with a decision reached. A comment is optional.",
    confirmLabel: "Complete",
  },
};

const MAIN_PATH = ["open", "investigating", "completed"] as const;

export function OpenQuestionDetailPage() {
  const { projectId, openQuestionId } = useParams<{ projectId: string; openQuestionId: string }>();
  const { user } = useAuth();
  const { showToast } = useToast();

  const [project, setProject] = useState<Project | null>(null);
  const [orgUsers, setOrgUsers] = useState<OrgUser[]>([]);
  const [openQuestion, setOpenQuestion] = useState<OpenQuestion | null>(null);
  const lifecycle = useProjectLifecycle(projectId, "open_question");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [comments, setComments] = useState<OpenQuestionComment[] | null>(null);
  const [files, setFiles] = useState<FileAsset[]>([]);

  const [editing, setEditing] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [optionalAction, setOptionalAction] = useState<OptionalCommentAction | null>(null);

  useEffect(() => {
    if (!projectId) return;
    api.get<Project>(`/api/v1/projects/${projectId}`).then((p) => {
      setProject(p);
      void api.get<OrgUser[]>(`/api/v1/orgs/${p.organization_id}/users`).then(setOrgUsers).catch(() => setOrgUsers([]));
    });
  }, [projectId]);

  useEffect(() => {
    if (!projectId || !openQuestionId) return;
    projectOpenQuestionApi.get(projectId, openQuestionId).then(setOpenQuestion).catch((err) => {
      setLoadError(toErrorMessage(err, "This Open Question could not be found, or you do not have access to it."));
    });
  }, [projectId, openQuestionId]);

  /** Reads the record again after a move made outside this page's own actions. */
  async function reloadRecord() {
    if (!projectId || !openQuestionId) return;
    try {
      setOpenQuestion(await projectOpenQuestionApi.get(projectId, openQuestionId));
    } catch (err) {
      showToast(toErrorMessage(err, "Could not reload this Open Question."), "error");
    }
  }

  async function reloadCommentsAndFiles() {
    if (!projectId || !openQuestionId) return;
    try {
      const [c, f] = await Promise.all([
        projectOpenQuestionApi.listComments(projectId, openQuestionId),
        projectOpenQuestionApi.listFiles(projectId, openQuestionId),
      ]);
      setComments(c);
      setFiles(f);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not load this Open Question's comments/files."), "error");
    }
  }

  useLoadOnChange(reloadCommentsAndFiles, [projectId, openQuestionId]);

  async function runTransition(action: () => Promise<OpenQuestion>, successMessage: string) {
    try {
      const updated = await action();
      showToast(successMessage);
      setOpenQuestion(updated);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not update this Open Question."), "error");
    }
  }

  async function saveEdit(values: OpenQuestionFieldValues) {
    if (!projectId || !openQuestion) return;
    setFormError(null);
    try {
      const updated = await projectOpenQuestionApi.update(projectId, openQuestion.id, { ...values, owner: openQuestion.owner });
      showToast("Open Question updated.");
      setEditing(false);
      setOpenQuestion(updated);
    } catch (err) {
      setFormError(toErrorMessage(err, "Could not update this Open Question."));
    }
  }

  async function assignOwner(owner: PrincipalRef | null) {
    if (!projectId || !openQuestion) return;
    try {
      const updated = await projectOpenQuestionApi.update(projectId, openQuestion.id, {
        question: openQuestion.question, context: openQuestion.context, evidence: openQuestion.evidence,
        priority: openQuestion.priority, due_date: openQuestion.due_date, owner,
      });
      showToast("Owner updated.");
      setOpenQuestion(updated);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not update this Open Question's owner."), "error");
    }
  }

  const rights = useRecordRights({ projectId }, "open_question", openQuestion?.id, openQuestion?.updated_at);
  const skipSteps = useSkipSteps<OpenQuestion>({
    lifecycle, current: openQuestion?.status ?? "", labels: OPEN_QUESTION_STATUS_LABEL, noun: "Open Question",
    move: (target, reason) => {
      if (!projectId || !openQuestion) return Promise.reject(new Error("This move is not available."));
      if (target === "completed") return withLifecycleSkip(reason, () => projectOpenQuestionApi.resolve(projectId, openQuestion.id));
      return Promise.reject(new Error("This move is not available."));
    },
    onMoved: setOpenQuestion,
    mayEnter: (state) => rights.may(state === "completed" ? "resolve" : "edit"),
  });

  if (!projectId || !openQuestionId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (openQuestion === null) return <Spinner />;

  /** Attaches a file to this record: the Attachments card and the Markdown fields' Picture button share it. */
  const uploadAttachment = async (file: File): Promise<FileAsset> => {
    const asset = await projectOpenQuestionApi.uploadFile(projectId, openQuestion.id, file);
    setFiles((prev) => [...prev, asset]);
    return asset;
  };

  // The next forward move: a plain call for the start of investigation, otherwise the move's comment dialog.
  // It goes to the next step the project uses (a project may turn Investigating off).
  const next = lifecycle.nextOnPath(MAIN_PATH, openQuestion.status);
  let promote: LifecyclePromote | undefined;
  if (next === "investigating") {
    promote = rights.promote("edit", OPEN_QUESTION_STATUS_LABEL.investigating, {
      to: "investigating",
      onPromote: () => runTransition(() => projectOpenQuestionApi.investigate(projectId, openQuestion.id), "Open Question moved to Investigating."),
    });
  } else if (next === "completed") {
    promote = rights.promote("resolve", OPEN_QUESTION_STATUS_LABEL.completed, { to: "completed", onPromote: () => setOptionalAction("resolve") });
  }

  const canEdit = rights.may("edit") && !openQuestion.is_locked;

  // An abandoned question was dropped from Open or Investigating; it sits after Investigating when that step was reached.
  const offPath = openQuestion.status === "abandoned"
    ? {
        key: "abandoned",
        label: OPEN_QUESTION_STATUS_LABEL.abandoned,
        description: OPEN_QUESTION_STATUS_DESCRIPTION.abandoned,
        locked: true,
        lockedReason: TERMINAL_LOCKED_REASON,
        after: lifecycle.lastOnPath(MAIN_PATH, "investigating"),
      }
    : undefined;

  return (
    <DetailLayout
      record={projectId ? { projectId, artefactType: "open_question", artefactId: openQuestion.id } : undefined}
      pictures={{ files, upload: canEdit ? uploadAttachment : undefined }}
      activity={projectId ? <RecordActivity projectId={projectId} artefactType="open_question" artefactId={openQuestion.id} refreshToken={recordActivityKey(openQuestion)} /> : undefined}
      aside={
        <ArtefactLinksPanel
          projectId={projectId}
          artefactType="open_question"
          artefactId={openQuestion.id}
        />
      }
    >
      <RecordHeader
        recordLabel="Open Question"
        title={markdownPlainText(openQuestion.question, { math: true })}
        code={openQuestion.unique_code}
        copy={{ artefactType: "open_question", code: openQuestion.unique_code, projectId }}
        tags={projectId ? <RecordTags projectId={projectId} artefactType="open_question" artefactId={openQuestion.id} /> : undefined}
        back={{ to: `/projects/${projectId}/modules/context_strategy/open-questions`, label: "Open questions" }}
        badges={
          <>
          <Badge tone={OPEN_QUESTION_STATUS_TONE[openQuestion.status]}>
            {OPEN_QUESTION_STATUS_LABEL[openQuestion.status]}
          </Badge>
          </>
        }
        subtitle={
          <>
            {OPEN_QUESTION_PRIORITY_LABEL[openQuestion.priority]} priority
            {openQuestion.due_date ? ` · due ${openQuestion.due_date}` : ""}
          </>
        }
        onEdit={canEdit ? () => setEditing(true) : undefined}
        endState={{
          artefactType: "open_question", recordId: openQuestion.id, projectId, onChanged: () => void reloadRecord(),
          stateLabels: OPEN_QUESTION_STATUS_LABEL, refreshKey: openQuestion.status,
        }}
        actions={[
          skipSteps.menuRow,
        ]}
        lifecycle={{
          steps: lifecycle.visibleSteps(
            lifecycleSteps(MAIN_PATH, OPEN_QUESTION_STATUS_LABEL, {
              descriptions: OPEN_QUESTION_STATUS_DESCRIPTION,
              locked: { completed: TERMINAL_LOCKED_REASON },
            }),
            openQuestion.status,
          ),
          current: openQuestion.status,
          offPath,
          promote,
          skip: skipSteps.track,
        }}
      />


        <DetailCard>
          {openQuestion.context && <RecordField markdown math label="Context" value={openQuestion.context} />}
          {openQuestion.evidence && <RecordField markdown math label="Evidence" value={openQuestion.evidence} />}

          <RecordPrincipalField
            label="Owner" ariaLabel="Open Question owner" principal={openQuestion.owner} orgUsers={orgUsers}
            organizationId={project?.organization_id} projectId={projectId} readOnly={!canEdit} onChange={assignOwner}
          />
        </DetailCard>


        <DetailCard heading="Evidence" rank="supporting">
          <FileAttachmentList
            files={files}
            disabled={openQuestion.is_locked}
            emptyHint={openQuestion.is_locked ? "This Open Question has reached a terminal outcome; new evidence can no longer be added." : undefined}
            onUpload={async (file) => { await uploadAttachment(file); }}
            onRemove={canEdit ? async (fileId) => {
              await projectOpenQuestionApi.unlinkFile(projectId, openQuestion.id, fileId);
              setFiles((prev) => prev.filter((f) => f.id !== fileId));
            } : undefined}
          />
        </DetailCard>

        <ArtefactCommentsSection
          comments={comments ?? []}
          currentUserId={user?.id}
          onPost={async (body) => {
            const comment = await projectOpenQuestionApi.addComment(projectId, openQuestion.id, body);
            setComments((prev) => [...(prev ?? []), comment]);
            return comment;
          }}
          onEdit={async (commentId, body) => {
            const updated = await projectOpenQuestionApi.editComment(projectId, openQuestion.id, commentId, body);
            setComments((prev) => (prev ?? []).map((c) => (c.id === commentId ? updated : c)));
          }}
          onDelete={async (commentId) => {
            await projectOpenQuestionApi.deleteComment(projectId, openQuestion.id, commentId);
            setComments((prev) => (prev ?? []).filter((c) => c.id !== commentId));
          }}
          onToggleReaction={async (commentId, reacted) => {
            await projectOpenQuestionApi.reactToComment(projectId, openQuestion.id, commentId, reacted);
            setComments((prev) => (prev ?? []).map((c) => (c.id === commentId ? toggledReaction(c, reacted) : c)));
          }}
          onUploadAttachment={async (commentId, file) => {
            const asset = await projectOpenQuestionApi.uploadCommentAttachment(projectId, openQuestion.id, commentId, file);
            setComments((prev) => (prev ?? []).map((c) => (c.id === commentId ? { ...c, attachments: [...c.attachments, asset] } : c)));
          }}
          onRemoveAttachment={async (commentId, fileId) => {
            await projectOpenQuestionApi.removeCommentAttachment(projectId, openQuestion.id, commentId, fileId);
            setComments((prev) => (prev ?? []).map((c) => (c.id === commentId ? { ...c, attachments: c.attachments.filter((a) => a.id !== fileId) } : c)));
          }}
        />

      {editing && (
        <OpenQuestionFormModal
          initial={openQuestion}
          error={formError}
          onCancel={() => { setEditing(false); setFormError(null); }}
          onSave={saveEdit}
        />
      )}

      {optionalAction && (
        <CommentConfirmDialog
          title={OPTIONAL_COMMENT_COPY[optionalAction].title}
          intro={OPTIONAL_COMMENT_COPY[optionalAction].body}
          ariaLabel="Transition comment"
          confirmLabel={OPTIONAL_COMMENT_COPY[optionalAction].confirmLabel}
          onConfirm={async (comment) => {
            setOptionalAction(null);
            await runTransition(
              () => projectOpenQuestionApi.resolve(projectId, openQuestion.id, comment),
              "Open Question completed.",
            );
          }}
          onCancel={() => setOptionalAction(null)}
        />
      )}

      {skipSteps.dialog}
    </DetailLayout>
  );
}
