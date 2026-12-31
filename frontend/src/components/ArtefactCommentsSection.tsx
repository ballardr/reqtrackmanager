/**
 * Module: components/ArtefactCommentsSection
 *
 * The one comment thread for every record type (Requirement, Change Request, Action, Strategy, Decision, Persona ...).
 *
 * Generic over the comment shape: any row structurally satisfying `ArtefactComment` works. Attachments (added while
 * composing or editing, removed while editing), edit, delete and the heart reaction are opt-in through callbacks;
 * edit only on the current user's own comments, delete where `canDelete` allows (the author, or a manager, by default)
 * after a plain confirmation, and a reaction counts once per person. A failed post or save keeps the text in its box and
 * shows an error toast. `renderMeta` adds a caller line under a comment's header; `onPost` may resolve to nothing when
 * the caller reloads its own list.
 *
 * It is one `DetailCard` ("Comments"); each comment is a flat row (`.comment-row`), because cards never nest. A host that
 * already is a card (the diagram editors' Selection card, whose Comments tab shows the thread) passes `bare` and receives
 * the same rows with no card around them.
 */
import { Heart, Paperclip, Pencil, Trash2 } from "lucide-react";
import { useState, type ReactNode } from "react";

import { FileDetailsToggle } from "./FileDetailsPanel";
import { fileUrl } from "../api/client";
import type { FileAsset } from "../api/types";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { t } from "../i18n/strings";
import { announceCommentPosted } from "../utils/commentEvents";
import { ConfirmDialog } from "./ConfirmDialog";
import { DetailCard } from "./DetailCard";
import { IconAction } from "./IconAction";
import { FileUploadTrigger } from "./FileUploadTrigger";
import { ItemRow } from "./ItemRow";
import { MarkdownEditor } from "./MarkdownEditor";
import { MarkdownView } from "./MarkdownView";
import { RemovableChip } from "./RemovableChip";
import { withDetailRank } from "./detailCardOrder";

const strings = t();

/** The structural shape of a comment this thread can render. */
export interface ArtefactComment {
  id: string;
  author_id: string | null;
  author_display_name: string;
  body: string;
  created_at: string;
  edited_at: string | null;
  attachments: FileAsset[];
  /** Whether the viewer may delete it (its author, or a manager); the author only when the server does not say. */
  can_delete?: boolean;
  /** How many people reacted, and whether the viewer did; absent where the host offers no reactions. */
  reaction_count?: number;
  reacted_by_me?: boolean;
}

export function ArtefactCommentsSection<T extends ArtefactComment>({
  comments,
  onPost,
  onUploadAttachment,
  onRemoveAttachment,
  onEdit,
  onDelete,
  onToggleReaction,
  canDelete,
  currentUserId,
  renderMeta,
  bare = false,
}: {
  comments: T[];
  onPost: (body: string) => Promise<T | void>;
  onUploadAttachment?: (commentId: string, file: File) => Promise<void>;
  onRemoveAttachment?: (commentId: string, fileId: string) => Promise<void>;
  onEdit?: (commentId: string, body: string) => Promise<void>;
  /** Deletes a comment with its files, after the person confirms; Delete is offered where `canDelete` allows. */
  onDelete?: (commentId: string) => Promise<void>;
  /** Adds or removes the viewer's heart on a comment (`reacted`: whether they had reacted); the heart is offered where given. */
  onToggleReaction?: (commentId: string, reacted: boolean) => Promise<void>;
  /** Narrows who is offered Delete beyond the comment's own `can_delete` (a diagram's pinned comments are removed from the drawing). */
  canDelete?: (comment: T) => boolean;
  currentUserId?: string;
  /** Extra content under each comment's header (chips, actions); nothing by default. */
  renderMeta?: (comment: T) => ReactNode;
  /** Draws the rows without their own `DetailCard`, for a host that is a card already. */
  bare?: boolean;
}) {
  const [newComment, setNewComment] = useState("");
  const [pendingFiles, setPendingFiles] = useState<File[]>([]);
  const [posting, setPosting] = useState(false);
  const { showToast } = useToast();
  const [editPendingFiles, setEditPendingFiles] = useState<File[]>([]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editBody, setEditBody] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);
  const [deleting, setDeleting] = useState<string | null>(null);

  async function submit() {
    if (!newComment.trim()) return;
    setPosting(true);
    try {
      const comment = await onPost(newComment);
      announceCommentPosted();
      for (const file of pendingFiles) {
        if (onUploadAttachment && comment) await onUploadAttachment(comment.id, file);
      }
      setNewComment("");
      setPendingFiles([]);
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    } finally {
      setPosting(false);
    }
  }

  function startEdit(comment: T) {
    setEditingId(comment.id);
    setEditBody(comment.body);
    setEditPendingFiles([]);
  }

  function cancelEdit() {
    setEditingId(null);
    setEditBody("");
    setEditPendingFiles([]);
  }

  async function saveEdit(commentId: string) {
    if (!editBody.trim()) return;
    setSavingEdit(true);
    try {
      if (onEdit) await onEdit(commentId, editBody);
      for (const file of editPendingFiles) {
        if (onUploadAttachment) await onUploadAttachment(commentId, file);
      }
      cancelEdit();
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    } finally {
      setSavingEdit(false);
    }
  }

  const mayEdit = (c: T) => Boolean(onEdit) && currentUserId !== undefined && currentUserId === c.author_id;
  const mayDelete = (c: T) =>
    Boolean(onDelete) && (c.can_delete ?? (currentUserId !== undefined && currentUserId === c.author_id)) && (canDelete?.(c) ?? true);

  const content = (
    <>
      {comments.length === 0 && <p className="text-muted" style={{ margin: 0 }}>No comments yet.</p>}
      {comments.map((c) => {
        const isEditing = editingId === c.id;
        return (
          <div key={c.id} className="comment-row stack" style={{ gap: "var(--space-2)" }}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <span style={{ fontWeight: 600 }}>{c.author_display_name}</span>
              <span className="text-muted" style={{ fontSize: "0.8rem" }}>
                {new Date(c.created_at).toLocaleString()}
                {c.edited_at && " (edited)"}
              </span>
            </div>
            {renderMeta?.(c)}
            {isEditing ? (
              <div className="stack" style={{ gap: "var(--space-2)" }}>
                <MarkdownEditor simple value={editBody} onChange={setEditBody} ariaLabel="Edit comment" />
                {c.attachments.length > 0 && (
                  <div className="row" style={{ gap: "0.6rem", flexWrap: "wrap" }}>
                    {c.attachments.map((a) => (
                      <RemovableChip key={a.id} label={a.filename} removeLabel={`Remove ${a.filename}`} onRemove={onRemoveAttachment && (() => onRemoveAttachment(c.id, a.id))} />
                    ))}
                  </div>
                )}
                {editPendingFiles.length > 0 && (
                  <div className="row" style={{ gap: "0.6rem", flexWrap: "wrap" }}>
                    {editPendingFiles.map((f, idx) => (
                      <RemovableChip key={idx} label={f.name} removeLabel={`Remove ${f.name}`} onRemove={() => setEditPendingFiles((files) => files.filter((_, i) => i !== idx))} />
                    ))}
                  </div>
                )}
                <div className="row">
                  {onUploadAttachment && (
                    <FileUploadTrigger
                      title="Attach a file"
                      aria-label="Attach a file"
                      onSelect={(file) => setEditPendingFiles((files) => [...files, file])}
                    >
                      <Paperclip size={14} />
                    </FileUploadTrigger>
                  )}
                  <button className="btn btn-primary" disabled={savingEdit || !editBody.trim()} onClick={() => saveEdit(c.id)}>
                    Save
                  </button>
                  <button className="btn" onClick={cancelEdit}>Cancel</button>
                </div>
              </div>
            ) : (
              <>
                <MarkdownView text={c.body} />
                {c.attachments.length > 0 && (
                  <div className="row" style={{ gap: "0.6rem", flexWrap: "wrap" }}>
                    {c.attachments.map((a) => (
                      <span key={a.id} className="row" style={{ gap: "var(--space-1)" }}>
                        <a href={fileUrl(a.id)} target="_blank" rel="noreferrer" className="row" style={{ gap: "var(--space-1)" }}>
                          <Paperclip size={12} /> {a.filename}
                        </a>
                        <FileDetailsToggle file={a} />
                      </span>
                    ))}
                  </div>
                )}
                {(onToggleReaction || mayEdit(c) || mayDelete(c)) && (
                  <div className="row" style={{ gap: "var(--space-1)", alignSelf: "flex-start" }}>
                    {onToggleReaction && (
                      <button
                        type="button" className="btn btn-sm" aria-label="Like this comment" title="Like this comment"
                        aria-pressed={c.reacted_by_me ?? false}
                        onClick={() => void onToggleReaction(c.id, c.reacted_by_me ?? false)}
                      >
                        <Heart fill={c.reacted_by_me ? "currentColor" : "none"} />
                        {(c.reaction_count ?? 0) > 0 ? c.reaction_count : ""}
                      </button>
                    )}
                    {mayEdit(c) && <IconAction label="Edit comment" onClick={() => startEdit(c)}><Pencil /></IconAction>}
                    {mayDelete(c) && <IconAction label="Delete comment" danger onClick={() => setDeleting(c.id)}><Trash2 /></IconAction>}
                  </div>
                )}
              </>
            )}
          </div>
        );
      })}
      <div className="stack">
        <ItemRow
          actions={
            <>
              {onUploadAttachment && (
                <FileUploadTrigger
                  title="Attach a file"
                  aria-label="Attach a file"
                  onSelect={(file) => setPendingFiles((files) => [...files, file])}
                >
                  <Paperclip size={14} />
                </FileUploadTrigger>
              )}
              <button className="btn" disabled={posting || !newComment.trim()} onClick={submit}>Add comment</button>
            </>
          }
        >
          <MarkdownEditor
            simple rows={1} value={newComment} onChange={setNewComment} ariaLabel="Add a comment"
            textareaProps={{ placeholder: "Add a comment…" }}
          />
        </ItemRow>
        {pendingFiles.length > 0 && (
          <div className="row" style={{ gap: "0.6rem", flexWrap: "wrap" }}>
            {pendingFiles.map((f, idx) => (
              <RemovableChip key={idx} label={f.name} removeLabel={`Remove ${f.name}`} onRemove={() => setPendingFiles((files) => files.filter((_, i) => i !== idx))} />
            ))}
          </div>
        )}
      </div>
      {deleting && (
        <ConfirmDialog
          title="Delete comment" message="This comment and its attachments will be deleted." confirmLabel="Delete comment"
          onCancel={() => setDeleting(null)}
          onConfirm={() => {
            const id = deleting;
            setDeleting(null);
            void onDelete?.(id);
          }}
        />
      )}
    </>
  );
  return bare ? <div className="stack">{content}</div> : <DetailCard heading="Comments">{content}</DetailCard>;
}

withDetailRank(ArtefactCommentsSection, "discussion");
