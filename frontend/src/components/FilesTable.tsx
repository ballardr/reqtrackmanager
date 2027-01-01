/**
 * Module: components/FilesTable
 *
 * The read-only list both Files pages draw, as a table or as tiles: preview and name, the origin the file hangs from (linked to the
 * record), uploader, time and size. Uploads happen from the record or the report image library.
 *
 * Each row links to its record, action or report setup inside the row's own project (`rowProjectId`), so a row of
 * another project in a widened list opens there. On the organisation page (`showProject`) a Project column links
 * to the project instead of the "From <project>" label a widened project list carries.
 */
import { Link } from "react-router-dom";

import { fileUrl } from "../api/client";
import { rowProjectId } from "../api/projectScope";
import type { ProjectFile } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { useOptionalColumns } from "../hooks/useOptionalColumns";
import { useRecordCode } from "../hooks/useRecordCode";
import { formatFileSize } from "../utils/formatFileSize";
import type { DirectoryColumn } from "./DirectoryTable";
import { FileDetailsToggle } from "./FileDetailsPanel";
import { FileThumbnail } from "./FileThumbnail";
import { ProjectScopeLabel } from "./ProjectScopeLabel";
import { RecordList } from "./RecordList";
import { cycleSort, type SortState } from "./sortState";
import { useViewMode } from "./ViewToggle";

/** The columns a Files page is ordered by, which the server applies before it cuts the page. */
export type FileSortKey = "filename" | "project" | "origin" | "uploaded_by" | "uploaded_at" | "size";

/**
 * @param files The rows to draw, as the server ordered them.
 * @param sort The order in force; null is the newest upload first.
 * @param onSortChange Receives the order a header click chooses.
 * @param projectId The project the page shows; a row without `from_project_id` belongs to it.
 * @param showProject Add a Project column (the organisation page, where every row names its project).
 */
export function FilesTable({ files, sort, onSortChange, projectId = "", showProject = false }: {
  files: ProjectFile[];
  sort: SortState<FileSortKey> | null;
  onSortChange: (sort: SortState<FileSortKey> | null) => void;
  projectId?: string;
  showProject?: boolean;
}) {
  const strings = useStrings();
  const recordCode = useRecordCode();
  const view = useViewMode("files", "list");

  function originLink(f: ProjectFile): { to: string; label: string } | null {
    const project = rowProjectId(f, projectId);
    if (f.source === "report_image") {
      return { to: `/projects/${project}/admin/reportSetup`, label: strings.files.reportImageOrigin };
    }
    if (f.source === "action_attachment" && f.action_id) {
      return {
        to: `/projects/${project}/actions/${f.action_id}`,
        label: f.action_unique_code ? `${recordCode.code(f.action_unique_code, f.from_project_code)} — ${f.action_title}` : (f.action_title ?? f.action_id),
      };
    }
    if (f.requirement_id) {
      return {
        to: `/projects/${project}/requirements/${f.requirement_id}`,
        label: f.requirement_unique_code
          ? `${recordCode.code(f.requirement_unique_code, f.from_project_code)} — ${f.requirement_name}`
          : (f.requirement_name ?? f.requirement_id),
      };
    }
    return null;
  }

  const columns: DirectoryColumn<ProjectFile>[] = [
    {
      key: "filename", label: strings.files.columnFilename, sortable: true,
      render: (f) => (
        <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap" }}>
          <FileThumbnail file={f.file} />
          <a href={fileUrl(f.file.id)} target="_blank" rel="noreferrer" style={{ overflowWrap: "anywhere" }}>{f.file.filename}</a>
          <FileDetailsToggle file={f.file} />
        </span>
      ),
    },
    ...(showProject ? [{
      key: "project", label: strings.files.columnProject, sortable: true, optional: true,
      render: (f: ProjectFile) => (f.from_project_id ? <Link to={`/projects/${f.from_project_id}`}>{f.from_project_name}</Link> : null),
    }] : []),
    {
      key: "origin", label: strings.files.columnOrigin, sortable: true, optional: true,
      render: (f) => {
        const link = originLink(f);
        return (
          <div className="stack" style={{ gap: "0.1rem" }}>
            <span className="text-muted" style={{ fontSize: "0.8rem" }}>{strings.files.sources[f.source]}</span>
            {link && <Link to={link.to}>{link.label}</Link>}
            {!showProject && <ProjectScopeLabel row={f} />}
          </div>
        );
      },
    },
    { key: "uploaded_by", label: strings.files.columnUploadedBy, sortable: true, optional: true, render: (f) => <span className="text-muted">{f.uploaded_by_display_name}</span> },
    { key: "uploaded_at", label: strings.files.columnUploadedAt, sortable: true, optional: true, render: (f) => <span className="text-muted">{new Date(f.file.created_at).toLocaleString()}</span> },
    { key: "size", label: strings.files.columnSize, sortable: true, optional: true, render: (f) => <span className="text-muted">{formatFileSize(f.file.size_bytes)}</span> },
  ];

  const shown = useOptionalColumns(showProject ? "org_files" : "project_files", columns, { empty: files.length === 0 });

  return (
    // filter-not-needed: the Files page that draws it holds the search and filters
    <RecordList
      ariaLabel={strings.files.title} columns={shown.columns} tools={shown.chooser}
      sort={sort} onSort={(key) => onSortChange(cycleSort(sort, key as FileSortKey))}
      rows={files} emptyState={null} view={view}
      rowKey={(f) => `${f.source}-${f.file.id}-${f.requirement_id ?? ""}-${f.action_id ?? ""}-${f.comment_id ?? ""}-${f.from_project_id ?? ""}`}
      tile={{
        name: (f) => f.file.filename, fileHref: (f) => fileUrl(f.file.id),
        picture: (f) => <FileThumbnail file={f.file} />, actions: (f) => <FileDetailsToggle file={f.file} />,
      }}
    />
  );
}
