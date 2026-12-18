/**
 * Module: modules/traceability/exceptionApi
 *
 * Thin wrappers over `api` (frontend/src/api/client.ts) for the traceability exception endpoints of
 * `backend/app/modules/traceability/exception_router.py`: the list, one exception and the actions on it, and its comments
 * and evidence in the shape the shared `RecordDiscussion` expects (`id` is the project id). A change to an exception can
 * change what covers a record, so each notifies `api/recordChanges`.
 */
import { api } from "../../api/client";
import { appendScopeParam, type ScopeListFilters } from "../../api/projectScope";
import { notifyRecordRelationsChanged } from "../../api/recordChanges";
import { appendTagParams, type TagListFilters } from "../../api/tags";
import type { FileAsset, PrincipalRef } from "../../api/types";
import type { ExceptionComment, ExceptionDetail, ExceptionStatus, TraceabilityException } from "./types";

const base = (projectId: string) => `/api/v1/projects/${projectId}/modules/traceability/exceptions`;
const one = (projectId: string, exceptionId: string) => `${base(projectId)}/${exceptionId}`;

/** The fields a request is raised with and later changed. */
export interface ExceptionValues {
  title: string;
  reason: string;
  requester: PrincipalRef | null;
  approver: PrincipalRef | null;
  expires_on: string | null;
  review_date: string | null;
}

/** A request for an exception: the record, the rule and the shared fields (a blank title is generated). */
export interface ExceptionRequest extends Omit<ExceptionValues, "title"> {
  artefact_type: string;
  artefact_id: string;
  rule_id: string;
  title: string | null;
}

/** An action on an exception, each its own route. */
export type ExceptionAction = "approve" | "reject" | "revoke" | "withdraw" | "resubmit" | "archive" | "unarchive";

/** Optional filters of the exception list. */
export interface ExceptionListFilters extends TagListFilters, ScopeListFilters {
  status?: ExceptionStatus;
  include_archived?: boolean;
  open_only?: boolean;
  record_id?: string;
}

/** Marks every computed status stale, then passes the answer on. */
function changed<T>(answer: T): T {
  notifyRecordRelationsChanged();
  return answer;
}

export const exceptionApi = {
  list(projectId: string, filters: ExceptionListFilters = {}) {
    const params = new URLSearchParams();
    if (filters.status) params.set("status", filters.status);
    if (filters.include_archived) params.set("include_archived", "true");
    if (filters.open_only) params.set("open_only", "true");
    if (filters.record_id) params.set("record_id", filters.record_id);
    appendTagParams(params, filters);
    appendScopeParam(params, filters);
    const query = params.toString();
    return api.get<TraceabilityException[]>(`${base(projectId)}${query ? `?${query}` : ""}`);
  },
  get: (projectId: string, exceptionId: string) => api.get<ExceptionDetail>(one(projectId, exceptionId)),
  create: (projectId: string, values: ExceptionRequest) => api.post<ExceptionDetail>(base(projectId), values).then(changed),
  update: (projectId: string, exceptionId: string, values: Partial<ExceptionValues>) =>
    api.patch<ExceptionDetail>(one(projectId, exceptionId), values).then(changed),
  /** Takes one of the actions; only the approval actions use the comment, which rejecting and revoking require. */
  act: (projectId: string, exceptionId: string, action: ExceptionAction, comment = "") =>
    api.post<ExceptionDetail>(
      `${one(projectId, exceptionId)}/${action}`, action === "archive" || action === "unarchive" ? undefined : { comment },
    ).then(changed),
  review: (projectId: string, exceptionId: string, nextReviewDate: string | null, notes: string) =>
    api.post<ExceptionDetail>(`${one(projectId, exceptionId)}/reviews`, { next_review_date: nextReviewDate, notes }).then(changed),

  listComments: (projectId: string, exceptionId: string) => api.get<ExceptionComment[]>(`${one(projectId, exceptionId)}/comments`),
  addComment: (projectId: string, exceptionId: string, body: string) =>
    api.post<ExceptionComment>(`${one(projectId, exceptionId)}/comments`, { body }),
  editComment: (projectId: string, exceptionId: string, commentId: string, body: string) =>
    api.patch<ExceptionComment>(`${one(projectId, exceptionId)}/comments/${commentId}`, { body }),
  uploadCommentAttachment: (projectId: string, exceptionId: string, commentId: string, file: File) =>
    api.postFile<FileAsset>(`${one(projectId, exceptionId)}/comments/${commentId}/files`, file),
  removeCommentAttachment: (projectId: string, exceptionId: string, commentId: string, fileId: string) =>
    api.delete<void>(`${one(projectId, exceptionId)}/comments/${commentId}/files/${fileId}`),
  deleteComment: (projectId: string, exceptionId: string, commentId: string) =>
    api.delete<void>(`${one(projectId, exceptionId)}/comments/${commentId}`),
  reactToComment: (projectId: string, exceptionId: string, commentId: string, reacted: boolean) =>
    (reacted ? api.put<void>(`${one(projectId, exceptionId)}/comments/${commentId}/reaction`) : api.delete<void>(`${one(projectId, exceptionId)}/comments/${commentId}/reaction`)),
  listFiles: (projectId: string, exceptionId: string) => api.get<FileAsset[]>(`${one(projectId, exceptionId)}/files`),
  uploadFile: (projectId: string, exceptionId: string, file: File) =>
    api.postFile<FileAsset>(`${one(projectId, exceptionId)}/files`, file),
  unlinkFile: (projectId: string, exceptionId: string, fileId: string) =>
    api.delete<void>(`${one(projectId, exceptionId)}/files/${fileId}`),
};
