/**
 * Module: modules/traceability/MatrixResult
 *
 * A generated traceability matrix drawn as the server returned it: the chain table (one row per path through the
 * columns) or the grid (first-column records against second-column records).
 *
 * Responsibilities:
 * - Name each record by code and title, linked to its page.
 * - Keep a gap apart from a record that exists but may not be shown to the viewer, and mark carried-over links.
 *
 * Design decisions: the columns are the matrix's own and a row's place is its place in the structure, so neither table
 * offers sorting.
 *
 * Dependencies: `DirectoryTable`, `modules/artefactPaths`.
 */
import { Check } from "lucide-react";
import { useContext } from "react";
import { Link } from "react-router-dom";

import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { Tooltip } from "../../components/Tooltip";
import { ProjectContext } from "../../context/ProjectContextValue";
import { useRecordCode } from "../../hooks/useRecordCode";
import { getArtefactPath } from "../artefactPaths";
import type { ChainCell, ChainView, GridView, MatrixRecord } from "./ruleTypes";

/**
 * The code of a matrix record as the viewer sees it. The server qualifies the code of a record of another project or of
 * the organisation, and every code where the organisation enforces it, so only a record of this project otherwise takes
 * the viewer's preference. A record of a type with no code carries its name there and no title, and is left as it is.
 */
function useMatrixCode(projectId: string): (record: MatrixRecord) => string {
  const { enforceCodeEverywhere } = useContext(ProjectContext);
  const { code } = useRecordCode();
  return (record) => (record.project_id === projectId && record.title && !enforceCodeEverywhere ? code(record.code) : record.code);
}

/** A record's code and title as a link to its page. */
function MatrixRecordName({ record, projectId }: { record: MatrixRecord; projectId: string }) {
  const path = getArtefactPath(record.artefact_type, record.project_id ?? projectId, record.record_id);
  const code = useMatrixCode(projectId)(record);
  const text = record.title && record.title !== record.code ? `${code} ${record.title}` : code;
  const content = <CellText lines={3}>{text}</CellText>;
  return path ? <Link to={path}>{content}</Link> : content;
}

function ChainCellContent({ cell, projectId, first }: { cell: ChainCell; projectId: string; first: boolean }) {
  if (!cell.record) {
    if (cell.not_shown > 0) return <span className="text-muted">{`${cell.not_shown} not shown`}</span>;
    return <Badge tone="warning">Missing link</Badge>;
  }
  return (
    <span className="stack" style={{ gap: "var(--space-1)", minWidth: 0 }}>
      <MatrixRecordName record={cell.record} projectId={projectId} />
      {!first && cell.phrases.length > 0 && <span className="text-muted" style={{ fontSize: "0.8rem" }}>{cell.phrases.join(", ")}</span>}
      {cell.inherited && <Badge tone="warning">Inherited</Badge>}
      {cell.not_shown > 0 && <span className="text-muted">{`+${cell.not_shown} not shown`}</span>}
    </span>
  );
}

/**
 * @param view The page of the chain table.
 * @param projectId The project the matrix was generated in.
 */
export function ChainTable({ view, projectId }: { view: ChainView; projectId: string }) {
  const rows = view.rows.map((cells, index) => ({ key: String(view.offset + index), cells }));
  const columns: DirectoryColumn<(typeof rows)[number]>[] = view.columns.map((column, index) => ({
    key: `column-${index}`,
    label: column.label,
    minWidth: index === 0 ? "12rem" : undefined,
    render: (row) => {
      const cell = row.cells[index];
      return cell ? <ChainCellContent cell={cell} projectId={projectId} first={index === 0} /> : null;
    },
  }));
  return (
    // filter-not-needed: `MatrixViewer` holds the search and filters
    <DirectoryTable
      alignTop ariaLabel="Traceability matrix" columns={columns} rows={rows} rowKey={(row) => row.key}
      emptyState={<p className="text-muted">No row matches.</p>}
    />
  );
}

/**
 * @param view The page of the grid.
 * @param projectId The project the matrix was generated in.
 */
export function GridTable({ view, projectId }: { view: GridView; projectId: string }) {
  const matrixCode = useMatrixCode(projectId);
  const linked = new Map(view.cells.map((cell) => [`${cell.row}:${cell.column}`, cell]));
  const rows = view.rows.map((record, index) => ({ record, index }));
  const columns: DirectoryColumn<(typeof rows)[number]>[] = [
    {
      key: "record", label: "Record", minWidth: "12rem",
      render: ({ record, index }) => {
        const hidden = view.not_shown[String(index)] ?? 0;
        return (
          <span className="stack" style={{ gap: "var(--space-1)", minWidth: 0 }}>
            <MatrixRecordName record={record} projectId={projectId} />
            {hidden > 0 && <span className="text-muted">{`${hidden} not shown`}</span>}
          </span>
        );
      },
    },
    ...view.columns.map((record, column): DirectoryColumn<(typeof rows)[number]> => ({
      key: `column-${record.record_id}`,
      label: (
        <Tooltip label={record.title}>
          <span>{matrixCode(record)}</span>
        </Tooltip>
      ),
      render: ({ index }) => {
        const cell = linked.get(`${index}:${column}`);
        if (!cell) return null;
        const text = `${cell.phrases.join(", ") || "Linked"}${cell.inherited ? " (inherited)" : ""}`;
        return (
          <Tooltip label={text}>
            <span role="img" aria-label={text} className={cell.inherited ? "text-muted" : undefined}>
              <Check size={16} aria-hidden="true" />
              {cell.inherited ? "*" : ""}
            </span>
          </Tooltip>
        );
      },
    })),
  ];
  return (
    <div className="stack">
      {view.truncated && <p className="text-muted">The grid shows the first columns only. Download a file for the whole matrix.</p>}
      {/* filter-not-needed: `MatrixViewer` holds the search and filters */}
      <DirectoryTable
        alignTop ariaLabel="Traceability grid" columns={columns} rows={rows} rowKey={({ record }) => record.record_id}
        emptyState={<p className="text-muted">No row matches.</p>}
      />
      {view.cells.some((cell) => cell.inherited) && <p className="text-muted">* Linked only through a carried-over link.</p>}
    </div>
  );
}
