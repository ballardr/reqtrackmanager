/**
 * Module: components/OrgResourcesTable
 *
 * The list, as a table or as tiles, of an organisation's shared resources on its Files page.
 *
 * Responsibilities:
 * - List each resource with a preview and download link, the uploader, the upload time (shown in local time), the size
 *   and the number of {requirements} that link it.
 * - Offer Delete on a row only when `canManage` (the server's answer), behind a confirmation that names the links
 *   removed with the file; a resource with links asks for its file name to be typed (Tier 2), one without asks plainly.
 *
 * Design decisions: read-only for everyone else, so a member sees the same list without the Actions column.
 * External dependencies: `FileThumbnail`, `FileDetailsToggle`, `ConfirmDialog`.
 */
import { Trash2 } from "lucide-react";
import { useState } from "react";

import { fileUrl } from "../api/client";
import type { OrgResource } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { useOptionalColumns } from "../hooks/useOptionalColumns";
import { useTableSort } from "../hooks/useTableSort";
import { formatFileSize } from "../utils/formatFileSize";
import { instantOf, type SortValue } from "../utils/sortRows";
import { ConfirmDialog } from "./ConfirmDialog";
import type { DirectoryColumn } from "./DirectoryTable";
import { FileDetailsToggle } from "./FileDetailsPanel";
import { FileThumbnail } from "./FileThumbnail";
import { RecordList } from "./RecordList";
import { useViewMode } from "./ViewToggle";

/** What each column orders by. */
const SORT_VALUES: Record<string, (r: OrgResource) => SortValue> = {
  filename: (r) => r.filename,
  uploaded_by: (r) => r.uploaded_by_display_name,
  uploaded_at: (r) => instantOf(r.created_at),
  size: (r) => r.size_bytes,
  linked: (r) => r.link_count,
};

/**
 * @param resources The rows to draw.
 * @param canManage Whether the person may delete (the server decides).
 * @param onDelete Deletes one resource by file id; resolves when the list has reloaded.
 */
export function OrgResourcesTable({
  resources, canManage, onDelete,
}: {
  resources: OrgResource[];
  canManage: boolean;
  onDelete: (fileId: string) => Promise<void>;
}) {
  const strings = useStrings();
  const [pending, setPending] = useState<OrgResource | null>(null);
  const view = useViewMode("org-resources", "list");
  const deleteButton = (r: OrgResource) => (
    <button
      type="button" className="btn btn-danger" title={strings.files.resources.deleteLabel(r.filename)}
      aria-label={strings.files.resources.deleteLabel(r.filename)} onClick={() => setPending(r)}
    >
      <Trash2 size={14} />
    </button>
  );

  const columns: DirectoryColumn<OrgResource>[] = [
    {
      key: "filename", label: strings.files.columnFilename, sortable: true,
      render: (r) => (
        <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap" }}>
          <FileThumbnail file={r} />
          <a href={fileUrl(r.id)} target="_blank" rel="noreferrer" style={{ overflowWrap: "anywhere" }}>{r.filename}</a>
          <FileDetailsToggle file={r} />
        </span>
      ),
    },
    { key: "uploaded_by", label: strings.files.columnUploadedBy, sortable: true, optional: true, render: (r) => <span className="text-muted">{r.uploaded_by_display_name}</span> },
    { key: "uploaded_at", label: strings.files.columnUploadedAt, sortable: true, optional: true, render: (r) => <span className="text-muted">{new Date(r.created_at).toLocaleString()}</span> },
    { key: "size", label: strings.files.columnSize, sortable: true, optional: true, render: (r) => <span className="text-muted">{formatFileSize(r.size_bytes)}</span> },
    { key: "linked", label: strings.files.resources.columnLinked, sortable: true, optional: true, render: (r) => <span className="text-muted">{r.link_count}</span> },
    ...(canManage ? [{
      key: "delete", label: <span className="sr-only">{strings.files.resources.columnActions}</span>, render: deleteButton,
    }] : []),
  ];

  const sorted = useTableSort(resources, SORT_VALUES);
  const shown = useOptionalColumns("org_resources", columns, { empty: resources.length === 0 });

  return (
    <>
      {/* filter-not-needed: the Files page that draws it holds the search and filters */}
      <RecordList
        framed ariaLabel={strings.files.tabSharedResources} columns={shown.columns} tools={shown.chooser}
        rows={sorted.rows} sort={sorted.sort} onSort={sorted.onSort} rowKey={(r) => r.id} emptyState={null} view={view}
        tile={{
          name: (r) => r.filename, fileHref: (r) => fileUrl(r.id), picture: (r) => <FileThumbnail file={r} />,
          actions: (r) => (
            <span className="row" style={{ gap: "var(--space-1)", flexWrap: "nowrap" }}>
              <FileDetailsToggle file={r} />
              {canManage && deleteButton(r)}
            </span>
          ),
        }}
      />
      {pending && (
        <ConfirmDialog
          title={strings.files.resources.deleteTitle(pending.filename)}
          message={strings.files.resources.deleteMessage(pending.link_count)}
          confirmLabel={strings.files.resources.deleteConfirm}
          requireTypedText={pending.link_count > 0 ? pending.filename : undefined}
          onCancel={() => setPending(null)}
          onConfirm={() => {
            const target = pending;
            setPending(null);
            void onDelete(target.id);
          }}
        />
      )}
    </>
  );
}
