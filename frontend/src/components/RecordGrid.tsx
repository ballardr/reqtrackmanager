/**
 * Module: components/RecordGrid
 *
 * The bulk edit grid of a record list (docs/ux-style-guide.md, "Pattern: bulk edit grid"): the list's own rows and
 * filters, with the type's editable columns as cells, so many records can be adjusted without opening each one.
 *
 * - **Data** comes from `GET .../records/{type}/grid` with the page's filters, so the grid shows what the list and
 *   its export show. A cell is the shared control for its kind (select, date, number, checkbox); free text is edited
 *   in the record's form, where it can grow.
 * - **Save** sends one request per changed row (`PATCH .../rows/{code}`) with the changed cells and their values at
 *   load, so one failing row never blocks the others and a cell someone else changed meanwhile is refused, not
 *   overwritten. A saved row is replaced by the server's answer; a failed row stays changed with its message under
 *   it. The outcome is one toast: "N saved, M failed". There is no Reload: the version lock catches a record changed
 *   elsewhere.
 * - **Read-only** rows and cells (a terminal record, another project's record, a score cell on a Pain Point scored
 *   per persona) are text with the reason in a keyboard-reachable tooltip. An Editing column says "Editable",
 *   "Partly editable" or "Read-only" for every row.
 * - **Columns**: the "Columns" menu chooses what shows beyond the code (default: context columns, editable columns,
 *   status, Editing); any other column of the type can be added as read-only text. The choice is kept per person and
 *   record type as the keys switched away from the default, so a column added later follows the default.
 * - **Keyboard**: Tab moves between cells; Enter (Shift+Enter) moves to the same column in the next (previous) row,
 *   as do the up and down arrows in a date or number cell; arrows in a select change its value as usual.
 *
 * - **Unsaved changes** are kept when the page's filters change and a row stays in the list, and as a browser draft
 *   (`useEditorDraft`) that is put back when the grid is opened again. A draft keeps each changed cell with the value it
 *   replaced; a cell whose record has changed since is not restored, and the person is told how many. Cmd or
 *   Ctrl+S saves. There is no Auto-save: a save writes one audited update per changed record.
 *
 * It knows no record type or module: columns, choices, locks and rules come from the server.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Columns3, Undo2 } from "lucide-react";
import { Link } from "react-router-dom";

import { recordTablesApi, type GridColumn, type GridRow, type RecordGridData, type RecordTablesApi } from "../api/recordTables";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useEditorDraft } from "../hooks/useEditorDraft";
import { useLatest } from "../hooks/useLatest";
import { useRecordCode } from "../hooks/useRecordCode";
import { useSaveShortcut } from "../hooks/useSaveShortcut";
import { useUiPreference } from "../hooks/useUiPreference";
import { useAuth } from "../context/AuthContext";
import { readEditorDraft } from "../utils/editorDrafts";
import { InlineCheckbox, InlineTextInput } from "./FormFields";
import { Badge } from "./Badge";
import { InlineSelect } from "./LabeledSelect";
import { MultiSelectDropdown } from "./MultiSelectDropdown";
import { Spinner } from "./Spinner";
import { Tooltip } from "./Tooltip";

/** Rows saved at once; each is its own request, this only bounds how many are in flight. */
const SAVE_CONCURRENCY = 5;

/** The key and label of the pseudo-column that states whether a row can be edited. */
const EDITING_KEY = "@editing";
const EDITING_LABEL = "Editing";

/** The column that carries a record's lifecycle status, shown by default so a locked row can be read against it. */
const STATUS_KEY = "status";

type Edits = Record<string, Record<string, string>>;

/** What the browser keeps of unsaved grid changes: the new values and the values they were changed from. */
interface GridDraft {
  edits: Edits;
  base: Edits;
}

/** @returns Whether `value` has the shape of a kept grid draft. */
function isGridDraft(value: unknown): value is GridDraft {
  const draft = value as Partial<GridDraft> | null;
  return typeof draft === "object" && draft !== null && typeof draft.edits === "object" && draft.edits !== null
    && typeof draft.base === "object" && draft.base !== null;
}

/**
 * @param draft The kept changes.
 * @param rows The rows now listed.
 * @returns The changes whose rows are listed and still hold the value the change was made from, and how many were left out.
 */
function restorableEdits(draft: GridDraft, rows: GridRow[]): { edits: Edits; dropped: number } {
  const byId = new Map(rows.map((row) => [row.id, row]));
  const edits: Edits = {};
  let dropped = 0;
  for (const [id, cells] of Object.entries(draft.edits)) {
    const row = byId.get(id);
    for (const [key, value] of Object.entries(cells)) {
      if (row && row.cells[key] === draft.base[id]?.[key]) (edits[id] ??= {})[key] = value;
      else dropped += 1;
    }
  }
  return { edits, dropped };
}

/** `values` without `key`. */
function without<T>(values: Record<string, T>, key: string): Record<string, T> {
  return Object.fromEntries(Object.entries(values).filter(([k]) => k !== key));
}

/**
 * @param projectId The project whose list this is.
 * @param recordType The registered record type.
 * @param filters The page's filters as a query string without `?` (the same the Export menu sends).
 * @param contextKeys Keys of read-only columns shown beside the code for orientation; defaults to the first text column.
 * @param recordHref Where a row's code links to (the record's page); omit for plain text.
 * @param toolbarHost An element to render the toolbar (Columns, Discard, Save and a divider) into, so a page can put it on the
 *   row of its view toggle: `<columns> <discard> <save> | <list> <grid>`. Omitted, the toolbar is part of the grid, beside the count.
 * @param onSaved Called after at least one row saved, so the page can refresh anything else it shows.
 * @param tables Injectable calls (stories pass fakes).
 */
export function RecordGrid({
  projectId, recordType, filters = "", contextKeys, recordHref, toolbarHost, onSaved, tables = recordTablesApi,
}: {
  projectId: string;
  recordType: string;
  filters?: string;
  contextKeys?: string[];
  recordHref?: (row: GridRow) => string;
  toolbarHost?: HTMLElement | null;
  onSaved?: () => void;
  tables?: RecordTablesApi;
}) {
  const { showToast } = useToast();
  const userId = useAuth().user?.id ?? "";
  const { listed } = useRecordCode();
  const [data, setData] = useState<RecordGridData | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [edits, setEdits] = useState<Edits>({});
  const [rowErrors, setRowErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [toggled, setToggled] = useUiPreference<string[]>(`grid_columns:${recordType}`, []);

  const draftKey = `record-grid.${projectId}.${recordType}`;
  const [restoredKey, setRestoredKey] = useState<string | null>(null);
  const restoring = useRef<string | null>(null);
  const toast = useLatest(showToast);
  useEffect(() => {
    let active = true;
    tables.grid(projectId, recordType, filters)
      .then((next) => {
        if (!active) return;
        setData(next);
        setLoadError(null);
        // Keep the changes of rows that are still listed; a row that left the list takes its changes with it.
        const present = new Set(next.rows.map((r) => r.id));
        setEdits((current) => Object.fromEntries(Object.entries(current).filter(([id]) => present.has(id))));
        // The kept draft of an earlier visit is put back once, on the first load of this grid.
        if (restoring.current === draftKey) return;
        restoring.current = draftKey;
        setRestoredKey(draftKey);
        const draft = next.can_edit ? readEditorDraft(userId, draftKey, isGridDraft) : null;
        if (!draft) return;
        const { edits: kept, dropped } = restorableEdits(draft.value, next.rows);
        setEdits((current) => ({ ...kept, ...current }));
        if (dropped > 0) toast.current(`${dropped} unsaved ${dropped === 1 ? "change was" : "changes were"} not restored because the record changed.`, "error");
      })
      .catch((err) => active && setLoadError(toErrorMessage(err, "Could not load the grid.")));
    return () => {
      active = false;
    };
  }, [tables, projectId, recordType, filters, userId, draftKey, toast]);

  const dirtyRows = Object.keys(edits).length;
  const draftValue = useMemo<GridDraft>(() => {
    const base: Edits = {};
    for (const row of data?.rows ?? []) {
      if (edits[row.id]) base[row.id] = Object.fromEntries(Object.keys(edits[row.id]).map((key) => [key, row.cells[key]]));
    }
    return { edits, base };
  }, [edits, data]);
  useEditorDraft({
    draftKey: data?.can_edit && restoredKey === draftKey ? draftKey : null, value: draftValue, baseVersion: 0,
    signature: JSON.stringify(edits), dirty: dirtyRows > 0,
  });
  useSaveShortcut(() => void saveAll(), dirtyRows > 0 && !saving && data?.can_edit === true);

  const defaults = useMemo(() => {
    if (!data) return new Set<string>();
    const context = contextKeys ?? data.columns.filter((c) => c.kind === "text").slice(0, 1).map((c) => c.key);
    return new Set([
      ...context, ...data.columns.filter((c) => c.editable || c.key === STATUS_KEY).map((c) => c.key), EDITING_KEY,
    ]);
  }, [data, contextKeys]);
  // A column with unsaved changes stays shown, so a change is never saved out of sight.
  const dirtyKeys = useMemo(() => new Set(Object.values(edits).flatMap((cells) => Object.keys(cells))), [edits]);
  const isShown = useCallback(
    (key: string) => dirtyKeys.has(key) || defaults.has(key) !== toggled.includes(key),
    [defaults, toggled, dirtyKeys],
  );
  const columns = useMemo(() => (data ? data.columns.filter((c) => isShown(c.key)) : []), [data, isShown]);
  const showEditing = isShown(EDITING_KEY);
  const toggleColumn = (key: string) => setToggled(toggled.includes(key) ? toggled.filter((k) => k !== key) : [...toggled, key]);

  const setCell = useCallback((row: GridRow, key: string, value: string) => {
    setEdits((current) => {
      const next = { ...current, [row.id]: { ...current[row.id] } };
      if (value === row.cells[key]) delete next[row.id][key];
      else next[row.id][key] = value;
      if (Object.keys(next[row.id]).length === 0) delete next[row.id];
      return next;
    });
    setRowErrors((current) => (row.id in current ? without(current, row.id) : current));
  }, []);

  async function saveAll() {
    if (!data) return;
    setSaving(true);
    const pending = data.rows.filter((r) => edits[r.id]);
    let saved = 0;
    let failed = 0;
    const errors: Record<string, string> = {};
    for (let start = 0; start < pending.length; start += SAVE_CONCURRENCY) {
      await Promise.all(pending.slice(start, start + SAVE_CONCURRENCY).map(async (row) => {
        const cells = edits[row.id];
        const expected = Object.fromEntries(Object.keys(cells).map((key) => [key, row.cells[key]]));
        try {
          const fresh = await tables.saveRow(projectId, recordType, row.code, cells, expected);
          saved += 1;
          setData((current) => current && { ...current, rows: current.rows.map((r) => (r.id === row.id ? fresh : r)) });
          setEdits((current) => without(current, row.id));
        } catch (err) {
          failed += 1;
          errors[row.id] = toErrorMessage(err, "Could not save this row.");
        }
      }));
    }
    setRowErrors(errors);
    setSaving(false);
    showToast(failed ? `${saved} saved, ${failed} failed.` : `${saved} saved.`, failed ? "error" : "success");
    if (saved) onSaved?.();
  }

  function moveFocus(e: React.KeyboardEvent<HTMLTableCellElement>, key: string, direction: 1 | -1) {
    e.preventDefault();
    let row = e.currentTarget.parentElement?.nextElementSibling ?? null;
    if (direction === -1) row = e.currentTarget.parentElement?.previousElementSibling ?? null;
    while (row) {
      const target = row.querySelector<HTMLElement>(`td[data-grid-col="${key}"] select:not(:disabled), td[data-grid-col="${key}"] input:not(:disabled), td[data-grid-col="${key}"] [tabindex]`);
      if (target) {
        target.focus();
        return;
      }
      row = direction === 1 ? row.nextElementSibling : row.previousElementSibling;
    }
  }

  if (loadError) return <p className="text-muted" role="alert">{loadError}</p>;
  if (data === null) return <Spinner />;
  if (data.rows.length === 0) return <p className="text-muted">No records match these filters.</p>;

  const columnCount = 1 + columns.length + (showEditing ? 1 : 0);
  const pickable = [...data.columns.map((c) => ({ key: c.key, label: c.label })), { key: EDITING_KEY, label: EDITING_LABEL }];
  const toolbar = (
    <>
      <MultiSelectDropdown
        triggerLabel="Columns" icon={<Columns3 size={16} aria-hidden="true" />} filterable
        options={pickable.map((c) => ({
          value: c.key, label: c.label, checked: isShown(c.key), disabled: dirtyKeys.has(c.key),
          title: "This column has unsaved changes; save or discard them to hide it.", optionLabel: `Show ${c.label}`, onToggle: () => toggleColumn(c.key),
        }))}
      />
      {data.can_edit && (
        <>
          <Tooltip label="Discard changes">
            <button className="btn btn-icon" type="button" aria-label="Discard changes" disabled={dirtyRows === 0 || saving} onClick={() => setEdits({})}>
              <Undo2 size={16} aria-hidden="true" />
            </button>
          </Tooltip>
          <button className="btn btn-primary" type="button" disabled={dirtyRows === 0 || saving} onClick={() => void saveAll()}>
            {saving ? "Saving…" : dirtyRows ? `Save ${dirtyRows} ${dirtyRows === 1 ? "change" : "changes"}` : "Save changes"}
          </button>
        </>
      )}
      {toolbarHost !== undefined && <span className="toolbar-divider" role="separator" aria-orientation="vertical" />}
    </>
  );
  return (
    <div className="stack">
      {toolbarHost && createPortal(toolbar, toolbarHost)}
      <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
        <span className="text-muted" role="status">
          {data.truncated
            ? `Showing the first ${data.rows.length} of ${data.total} records. Narrow the filters to see the rest.`
            : `${data.total} ${data.total === 1 ? "record" : "records"}`}
          {!data.can_edit && " · You can view these records but not change them here."}
        </span>
        {toolbarHost === undefined && <div className="row" style={{ alignItems: "center" }}>{toolbar}</div>}
      </div>
      <div style={{ overflowX: "auto" }}>
        <table className="record-grid" aria-label={`${data.label} grid`}>
          <thead>
            <tr>
              <th scope="col">Code</th>
              {columns.map((c) => <th key={c.key} scope="col">{c.label}</th>)}
              {showEditing && <th scope="col">{EDITING_LABEL}</th>}
            </tr>
          </thead>
          <tbody>
            {data.rows.map((row) => (
              <GridRowView
                key={row.id} row={row} shownCode={listed(row.code, row.project_id === projectId)} columns={columns} showEditing={showEditing} edits={edits[row.id]}
                canEdit={data.can_edit && !saving} columnCount={columnCount} error={rowErrors[row.id]}
                href={recordHref?.(row)} onChange={setCell} onMove={moveFocus}
              />
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** One row (and its error row): the code, then per shown column a control, a locked value or plain text, and the row's editing state. */
function GridRowView({
  row, shownCode, columns, showEditing, edits, canEdit, columnCount, error, href, onChange, onMove,
}: {
  row: GridRow;
  /** The record's code by the record code rule; the controls are named with the code as listed. */
  shownCode: string;
  columns: GridColumn[];
  showEditing: boolean;
  edits: Record<string, string> | undefined;
  canEdit: boolean;
  columnCount: number;
  error: string | undefined;
  href: string | undefined;
  onChange: (row: GridRow, key: string, value: string) => void;
  onMove: (e: React.KeyboardEvent<HTMLTableCellElement>, key: string, direction: 1 | -1) => void;
}) {
  const rowLocked = !canEdit || row.read_only !== null;
  return (
    <>
      <tr className={row.read_only ? "record-grid__row--read-only" : undefined}>
        <td>
          {href ? <Link to={href}>{shownCode}</Link> : shownCode}
          {row.read_only && <span className="sr-only"> ({row.read_only})</span>}
        </td>
        {columns.map((column) => {
          if (!column.editable) return <td key={column.key}>{row.cells[column.key]}</td>;
          const value = edits?.[column.key] ?? row.cells[column.key] ?? "";
          const reason = row.read_only ?? row.locks[column.key] ?? null;
          const dirty = edits !== undefined && column.key in edits;
          return (
            <td
              key={column.key} data-grid-col={column.key} className={dirty ? "record-grid__cell--changed" : undefined}
              onKeyDown={(e) => {
                const target = e.target as HTMLElement;
                const isSelect = target.tagName === "SELECT";
                if (e.key === "Enter" && target.tagName !== "BUTTON") onMove(e, column.key, e.shiftKey ? -1 : 1);
                else if (!isSelect && (e.key === "ArrowDown" || e.key === "ArrowUp") && column.kind !== "bool") onMove(e, column.key, e.key === "ArrowDown" ? 1 : -1);
              }}
            >
              {reason || rowLocked ? (
                <LockedValue value={value} reason={reason ?? "You do not have permission to change these records."} />
              ) : (
                <GridCellControl column={column} code={row.code} value={value} onChange={(next) => onChange(row, column.key, next)} />
              )}
            </td>
          );
        })}
        {showEditing && <td><EditingState row={row} canEdit={canEdit} /></td>}
      </tr>
      {error && (
        <tr><td colSpan={columnCount} className="record-grid__error" role="alert">{shownCode}: {error}</td></tr>
      )}
    </>
  );
}

/** Whether a row can be edited, as a label (never colour alone) with the reason in a tooltip reachable by keyboard. */
function EditingState({ row, canEdit }: { row: GridRow; canEdit: boolean }) {
  const lockReasons = [...new Set(Object.values(row.locks))];
  const reason = row.read_only ?? (canEdit ? null : "You do not have permission to change these records.");
  if (reason === null && lockReasons.length === 0) return <span className="text-muted">Editable</span>;
  const label = reason !== null ? "Read-only" : "Partly editable";
  const why = reason ?? lockReasons.join(" ");
  return (
    <Tooltip label={why} wrap>
      <Badge tone={reason !== null ? "warning" : "muted"} tabIndex={0}>
        {label}
        <span className="sr-only"> ({why})</span>
      </Badge>
    </Tooltip>
  );
}

/** A value that cannot be changed, with the reason in a tooltip; focusable so the reason is reachable by keyboard. */
function LockedValue({ value, reason }: { value: string; reason: string }) {
  return (
    <Tooltip label={reason} wrap>
      <span className="record-grid__locked" tabIndex={0}>
        {value || "–"}
        <span className="sr-only"> ({reason})</span>
      </span>
    </Tooltip>
  );
}

/** The shared control for a column's kind. */
function GridCellControl({
  column, code, value, onChange,
}: {
  column: GridColumn;
  code: string;
  value: string;
  onChange: (value: string) => void;
}) {
  const ariaLabel = `${column.label} for ${code}`;
  if (column.kind === "bool") {
    return <InlineCheckbox ariaLabel={ariaLabel} checked={value === "true"} onChange={(checked) => onChange(checked ? "true" : "false")} />;
  }
  if (column.kind === "date") return <InlineTextInput ariaLabel={ariaLabel} type="date" value={value} onChange={onChange} />;
  if (column.kind === "number") return <InlineTextInput ariaLabel={ariaLabel} type="number" value={value} onChange={onChange} />;
  if (column.kind === "enum" && column.choices) {
    // A value the list does not offer (a retired type) stays selectable so it is shown, not silently replaced.
    const choices = value && !column.choices.includes(value) ? [value, ...column.choices] : column.choices;
    return (
      <InlineSelect
        ariaLabel={ariaLabel} value={value} onChange={onChange} options={choices.map((c) => ({ value: c, label: c }))}
        placeholder={column.required ? null : "–"}
      />
    );
  }
  return <InlineTextInput ariaLabel={ariaLabel} value={value} onChange={onChange} />;
}
