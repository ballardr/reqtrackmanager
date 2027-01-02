/**
 * Module: components/FileAttachmentList
 *
 * Shared "list of files + upload/remove controls" block for requirement and action attachments (C-M-02). It is
 * fully prop-driven, like `ArtefactCommentsSection`: it knows neither the entity nor the API path; the caller supplies
 * `onUpload`/`onRemove`.
 *
 * `disabled` covers a locked record (C-G-12) and a reader who may not change the files: nothing is uploaded or removed.
 * `emptyHint` then gives the reason in the upload control's place; without one an empty list says that it has no files.
 *
 * A picture's row also has an info button for its details (`FileDetailsToggle`) and a lock button marking it
 * confidential, which keeps it out of reports only. The lock button is shown to the people who may change the mark (the
 * uploader and those who manage the project), as the server says for the pictures of the list; everybody sees the badge of
 * a marked picture. The list makes both calls itself.
 */
import { Lock, Paperclip, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";

import { isPictureFile } from "../api/fileDetails";
import { confidentialAccess, setFileConfidential } from "../api/fileConfidential";
import { fileUrl } from "../api/client";
import type { FileAsset } from "../api/types";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useStrings } from "../context/TerminologyContext";
import { Badge } from "./Badge";
import { FileDetailsToggle } from "./FileDetailsPanel";
import { FileUploadTrigger } from "./FileUploadTrigger";

export function FileAttachmentList({
  files,
  onUpload,
  onRemove,
  disabled = false,
  emptyHint,
  setConfidential = setFileConfidential,
  markable = confidentialAccess,
}: {
  files: FileAsset[];
  onUpload?: (file: File) => Promise<void>;
  onRemove?: (fileId: string) => Promise<void>;
  disabled?: boolean;
  emptyHint?: string;
  /** Sets or clears a file's confidential mark (the live call by default). */
  setConfidential?: (fileId: string, confidential: boolean) => Promise<FileAsset>;
  /** Of the files given, those whose mark the person may change (the live call by default). */
  markable?: (fileIds: readonly string[]) => Promise<string[]>;
}) {
  const strings = useStrings();
  const text = strings.fileConfidential;
  const noFiles = strings.fileAttachments.none;
  const { showToast } = useToast();
  const [marks, setMarks] = useState<Record<string, boolean>>({});
  const [mayMark, setMayMark] = useState<ReadonlySet<string>>(new Set());
  const pictures = files.filter(isPictureFile).map((f) => f.id).sort().join(",");
  useEffect(() => {
    if (pictures === "") return undefined;
    let active = true;
    // Without an answer no lock button is offered; the mark itself stays visible.
    markable(pictures.split(",")).then((ids) => { if (active) setMayMark(new Set(ids)); }, () => undefined);
    return () => { active = false; };
  }, [pictures, markable]);
  const confidential = (f: FileAsset) => marks[f.id] ?? f.confidential;

  async function toggle(f: FileAsset) {
    const next = !confidential(f);
    try {
      const saved = await setConfidential(f.id, next);
      setMarks((prev) => ({ ...prev, [f.id]: saved.confidential }));
      showToast(saved.confidential ? text.marked(f.filename) : text.cleared(f.filename));
    } catch (err) {
      showToast(toErrorMessage(err, text.failed), "error");
    }
  }

  return (
    <div className="stack">
      {files.map((f) => (
        <div key={f.id} className="row" style={{ justifyContent: "space-between" }}>
          <span className="row" style={{ gap: "var(--space-2)", minWidth: 0 }}>
            <a href={fileUrl(f.id)} target="_blank" rel="noreferrer" style={{ overflowWrap: "anywhere" }}>
              {f.filename}
            </a>
            {confidential(f) && <Badge tone="warning" icon={<Lock size={12} aria-hidden="true" />}>{text.badge}</Badge>}
          </span>
          <div className="row" style={{ gap: "var(--space-1)" }}>
            <FileDetailsToggle file={f} />
            {mayMark.has(f.id) && (
              <button
                type="button" className="btn btn-sm btn-icon" aria-pressed={confidential(f)} onClick={() => void toggle(f)}
                aria-label={confidential(f) ? text.clear(f.filename) : text.mark(f.filename)}
                title={confidential(f) ? text.clear(f.filename) : text.mark(f.filename)}
              >
                <Lock aria-hidden="true" />
              </button>
            )}
            {onRemove && !disabled && (
              <button
                className="btn btn-sm btn-icon btn-danger"
                title={`Remove ${f.filename}`}
                aria-label={`Remove ${f.filename}`}
                onClick={() => onRemove(f.id)}
              >
                <Trash2 />
              </button>
            )}
          </div>
        </div>
      ))}
      {files.some((f) => mayMark.has(f.id)) && (
        <p className="text-muted" style={{ margin: 0, fontSize: "0.85rem" }}>
          {text.explain}
        </p>
      )}
      {disabled ? (
        (emptyHint || files.length === 0) && (
          <p className="text-muted" style={{ margin: 0, fontSize: "0.85rem" }}>
            {emptyHint ?? noFiles}
          </p>
        )
      ) : (
        onUpload && (
          <FileUploadTrigger onSelect={onUpload} title="Attach a file" aria-label="Attach a file">
            <Paperclip size={14} /> Attach a file
          </FileUploadTrigger>
        )
      )}
    </div>
  );
}
