/**
 * Module: pages/ActionDetailPage
 *
 * One requirement action as a routed page: its fields, the result recorded for each requirement it serves, its
 * attachments, comments, links and activity.
 *
 * Design decisions: the page offers what the reader may do (`useRecordRights`, right `edit`). Without it, and for a
 * withdrawn action, the fields, results and attachments are read-only; comments stay open to every member.
 *
 * External dependencies: the actions API, `RecordHeader`, `ActionFields`, `ActionResultsCard`, `FileAttachmentList`.
 */
import { useMutation } from "../hooks/useMutation";
import { useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";

import { api } from "../api/client";
import { setCommentReaction } from "../api/commentReaction";
import type {
  ActionTypeDefinition,
  Comment,
  FileAsset,
  OrgUser,
  PrincipalRef,
  RequirementAction,
} from "../api/types";
import { principalRef, REQUIREMENT_ACTION_STATUS_LABEL, savedPrincipalDisplay } from "../api/types";
import { ArtefactLinksPanel } from "../components/ArtefactLinksPanel";
import { RecordActivity } from "../components/RecordActivity";
import { recordActivityKey } from "../components/recordActivityKey";
import { RecordTags } from "../components/RecordTags";
import { ArtefactCommentsSection } from "../components/ArtefactCommentsSection";
import { DetailLayout } from "../components/DetailLayout";
import { FileAttachmentList } from "../components/FileAttachmentList";
import { PrincipalBadge } from "../components/PrincipalBadge";
import { Spinner } from "../components/Spinner";
import { useAuth } from "../context/AuthContext";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage } from "../context/ToastContext";
import { RecordHeader } from "../components/RecordHeader";
import { lifecycleSteps } from "../components/lifecycleSteps";
import { ActionFields } from "../components/ActionFields";
import { ActionResultsCard } from "../components/ActionResultsCard";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { useRecordRights } from "../hooks/useRecordRights";
import { DetailCard } from "../components/DetailCard";
import { SettingsForm } from "../components/SettingsForm";
import { anyChanged } from "../utils/anyChanged";

/** The fields of an action as the page edits them. */
interface ActionForm { title: string; description: string; actionTypeId: string; assignee: PrincipalRef | null; dueDate: string }

/** @param action The stored action. @returns Its fields as the page edits them. */
function storedForm(action: RequirementAction): ActionForm {
  return {
    title: action.title, description: action.description, actionTypeId: action.action_type_id,
    assignee: principalRef(action.assignee), dueDate: action.due_date ?? "",
  };
}

/**
 * Detail view for a single requirement action: its fields, the result recorded for each requirement it serves
 * (`ActionResultsCard`; an action has no outcome state of its own), its file attachments (`FileAttachmentList`) and the shared `ArtefactCommentsSection`.
 */
export function ActionDetailPage() {
  const run = useMutation();
  const strings = useStrings();
  const { projectId, actionId } = useParams<{ projectId: string; actionId: string }>();
  const { user } = useAuth();
  const [action, setAction] = useState<RequirementAction | null>(null);
  const [actionTypes, setActionTypes] = useState<ActionTypeDefinition[]>([]);
  const [orgUsers, setOrgUsers] = useState<OrgUser[]>([]);
  const [organizationId, setOrganizationId] = useState<string | undefined>(undefined);
  const [files, setFiles] = useState<FileAsset[]>([]);
  const [comments, setComments] = useState<Comment[]>([]);

  const [form, setForm] = useState<ActionForm>({ title: "", description: "", actionTypeId: "", assignee: null, dueDate: "" });
  // Guards `form` against `reload()`, which runs after every unrelated mutation on this page (comment, file upload,
  // requirement link) and is not awaited, so it can still be in flight when the form is edited and saved and would
  // reset the edit to its last-saved value before Save is clicked (the race `advancedDirtyRef` in OrgAdminPage.tsx
  // guards, see docs/decisions.md). Set by every field's onChange via `updateForm`, cleared once `save()` succeeds.
  const formDirtyRef = useRef(false);

  function updateForm(updater: (f: typeof form) => typeof form) {
    formDirtyRef.current = true;
    setForm(updater);
  }

  const [loadError, setLoadError] = useState<string | null>(null);
  async function reload() {
    if (!projectId || !actionId) return;
    const [a, types, comm, fls] = await Promise.all([
      api.get<RequirementAction>(`/api/v1/projects/${projectId}/actions/${actionId}`),
      api.get<ActionTypeDefinition[]>(`/api/v1/projects/${projectId}/action-types`),
      api.get<Comment[]>(`/api/v1/projects/${projectId}/actions/${actionId}/comments`),
      api.get<FileAsset[]>(`/api/v1/projects/${projectId}/actions/${actionId}/files`),
    ]);
    setAction(a);
    setActionTypes(types);
    setComments(comm);
    setFiles(fls);
    if (!formDirtyRef.current) {
      setForm(storedForm(a));
    }
  }

  // The initial load reports a missing or inaccessible record instead of leaving the spinner up.
  async function loadRecord() {
    try {
      await reload();
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, "This action could not be found, or you do not have access to it."));
    }
  }

  useLoadOnChange(loadRecord, [projectId, actionId]);

  useEffect(() => {
    if (!projectId) return;
    (async () => {
      try {
        const project = await api.get<{ organization_id: string }>(`/api/v1/projects/${projectId}`);
        setOrganizationId(project.organization_id);
        setOrgUsers(await api.get<OrgUser[]>(`/api/v1/orgs/${project.organization_id}/users`));
      } catch {
        // No org role reachable — the assignee select below simply has
        // nothing to offer besides "Unassigned"; not fatal to the page.
      }
    })();
  }, [projectId]);

  async function save() {
    await api.patch(`/api/v1/projects/${projectId}/actions/${actionId}`, {
      title: form.title,
      description: form.description,
      action_type_id: form.actionTypeId,
      assignee: form.assignee,
      due_date: form.dueDate || null,
    });
    formDirtyRef.current = false;
    await reload();
  }

  async function uploadFile(file: File) {
    if (!(await run(() => api.postFile(`/api/v1/projects/${projectId}/actions/${actionId}/files`, file), "upload", "file"))) return;
    reload();
  }

  /** Attaches a picture file to this record for a Markdown field's Picture button; resolves to the new attachment. */
  async function attachPicture(file: File): Promise<FileAsset> {
    const asset = await api.postFile<FileAsset>(`/api/v1/projects/${projectId}/actions/${actionId}/files`, file);
    setFiles((prev) => [...prev, asset]);
    return asset;
  }

  async function removeFile(fileId: string) {
    if (!(await run(() => api.delete(`/api/v1/projects/${projectId}/actions/${actionId}/files/${fileId}`), "remove", "file"))) return;
    reload();
  }

  async function postComment(body: string): Promise<Comment> {
    const comment = await api.post<Comment>(`/api/v1/projects/${projectId}/actions/${actionId}/comments`, { body });
    reload();
    return comment;
  }

  async function editComment(commentId: string, body: string) {
    await api.patch(`/api/v1/projects/${projectId}/actions/${actionId}/comments/${commentId}`, { body });
    reload();
  }

  async function deleteComment(commentId: string) {
    if (!(await run(() => api.delete(`/api/v1/projects/${projectId}/actions/${actionId}/comments/${commentId}`), "delete", "comment"))) return;
    reload();
  }

  async function toggleReaction(commentId: string, reacted: boolean) {
    const url = `/api/v1/projects/${projectId}/actions/${actionId}/comments/${commentId}/reaction`;
    if (!(await run(() => setCommentReaction(url, reacted), { failure: "Could not update the reaction." }))) return;
    reload();
  }

  async function uploadCommentAttachment(commentId: string, file: File) {
    await api.postFile(`/api/v1/projects/${projectId}/actions/${actionId}/comments/${commentId}/files`, file);
    reload();
  }

  async function removeCommentAttachment(commentId: string, fileId: string) {
    if (!(await run(() => api.delete(`/api/v1/projects/${projectId}/actions/${actionId}/comments/${commentId}/files/${fileId}`), "remove", "comment attachment"))) return;
    reload();
  }

  const rights = useRecordRights({ projectId }, "requirement_action", action?.id, action?.updated_at);

  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (!action) return <Spinner />;
  const readOnly = action.status === "withdrawn" || !rights.may("edit");

  return (
    <DetailLayout
      record={projectId && actionId ? { projectId, artefactType: "requirement_action", artefactId: actionId } : undefined}
      pictures={{ files, upload: readOnly ? undefined : attachPicture }}
      activity={projectId && actionId ? <RecordActivity projectId={projectId} artefactType="requirement_action" artefactId={actionId} refreshToken={recordActivityKey(action)} /> : undefined}
      contained={false}
      aside={
        projectId && actionId ? (
          <ArtefactLinksPanel projectId={projectId} artefactType="requirement_action" artefactId={actionId} />
        ) : null
      }
    >
      <RecordHeader
        recordLabel={strings.actions.recordLabel}
        back={projectId ? { to: `/projects/${projectId}/actions`, label: strings.actions.title } : undefined}
        title={action.title}
        code={action.unique_code}
        copy={{ artefactType: "requirement_action", code: action.unique_code, projectId }}
        tags={projectId && actionId ? <RecordTags projectId={projectId} artefactType="requirement_action" artefactId={actionId} /> : undefined}
        endState={projectId && actionId ? {
          artefactType: "requirement_action", recordId: actionId, projectId, onChanged: reload,
          stateLabels: REQUIREMENT_ACTION_STATUS_LABEL, refreshKey: action.status,
        } : undefined}
        lifecycle={{
          steps: lifecycleSteps(["active"], REQUIREMENT_ACTION_STATUS_LABEL, { descriptions: strings.actions.stateDescription }),
          current: action.status,
          offPath: { key: "withdrawn", label: REQUIREMENT_ACTION_STATUS_LABEL.withdrawn, description: strings.actions.stateDescription.withdrawn, after: "active" },
        }}
      />

          <DetailCard>
            <SettingsForm
              dirty={anyChanged([[form, storedForm(action)]])} onSave={save} readOnly={readOnly}
              successMessage={strings.mutation.success("action", strings.mutation.past.save)}
            >
              <ActionFields
                values={form}
                onChange={(v) => updateForm(() => v)}
                actionTypes={actionTypes}
                orgUsers={orgUsers}
                organizationId={organizationId}
                projectId={projectId}
                disabled={readOnly}
                assigneeDisplay={savedPrincipalDisplay(form.assignee, action.assignee)}
                archivedAssignee={<PrincipalBadge principal={action.assignee} placeholder={strings.reviews.unassigned} />}
              />
            </SettingsForm>
          </DetailCard>

          {projectId && (
            <ActionResultsCard projectId={projectId} action={action} disabled={readOnly} onChanged={setAction} />
          )}

          <DetailCard heading={strings.requirements.attachments} rank="supporting">
            <FileAttachmentList files={files} onUpload={uploadFile} onRemove={removeFile} disabled={readOnly} />
          </DetailCard>

          <ArtefactCommentsSection
            comments={comments}
            onPost={postComment}
            onToggleReaction={toggleReaction}
            onUploadAttachment={uploadCommentAttachment}
            onRemoveAttachment={removeCommentAttachment}
            onEdit={editComment}
            onDelete={deleteComment}
            currentUserId={user?.id}
          />
    </DetailLayout>
  );
}
