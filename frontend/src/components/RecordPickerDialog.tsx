/**
 * Module: components/RecordPickerDialog
 *
 * Chooses records of the project, one or many at once, for anything that names a record by its type and id.
 *
 * Responsibilities: ask for the record type, show that type's list with its search, status, tag, component and related project
 * filters, and hand back the records chosen. What is done with them is the caller's.
 *
 * Design decisions:
 * - The rows come from the record table every registered type has (`.../records/{type}/grid`), so a type added later is offered
 *   with no change here and a reader sees only records they may view.
 * - Choosing another type keeps nothing of the earlier choice, so what is added is what the dialog shows.
 * - The filters are kept in the dialog, never in the address, which belongs to the page beneath.
 * - A list longer than the server returns says so, and the search then asks the server where the type supports it.
 *
 * External dependencies: `Modal`, `FilteredList`, `DirectoryTable`, `api/recordTables`.
 */
import { useEffect, useMemo, useState } from "react";

import { recordTablesApi, type RecordGridData, type RecordTablesApi } from "../api/recordTables";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage } from "../context/ToastContext";
import { useLatest } from "../hooks/useLatest";
import { useRecordCode } from "../hooks/useRecordCode";
import { useProjectScope } from "../hooks/useProjectScope";
import { useTagFilter } from "../hooks/useTagFilter";
import { addSharedListFilters } from "../utils/listFilterParams";
import { sortRows } from "../utils/sortRows";
import { CellText } from "./CellText";
import { DirectoryTable } from "./DirectoryTable";
import { FilteredList, type ActiveFilter } from "./FilteredList";
import { FilterSelect } from "./FilterSelect";
import { FormActions } from "./FormActions";
import { LabeledSelect } from "./LabeledSelect";
import { LoadFailed } from "./LoadFailed";
import { Modal } from "./Modal";
import { Notice } from "./Notice";
import { ProjectScopeFilter } from "./ProjectScopeFilter";
import { cycleSort, type SortState } from "./sortState";
import { Spinner } from "./Spinner";
import { TagFilterField } from "./TagFilterField";

/** How long typing rests before the server is asked. */
const SEARCH_PAUSE_MS = 300;
/** Rows drawn before "Show more". */
const PAGE = 50;

/** A record that was chosen. */
export interface PickedRecord {
  type: string;
  id: string;
  /** Its code as the person sees it. */
  code: string;
  title: string;
}

interface Row {
  type: string;
  id: string;
  code: string;
  /** Whether the project owns it. */
  own: boolean;
  title: string;
  status: string;
}

/** One page of a type's list with what it was asked for. */
interface Loaded {
  key: string;
  data: RecordGridData;
  /** Whether the type's list can be searched by the server. */
  searchable: boolean;
}

/**
 * @param projectId The project whose records are offered.
 * @param title The dialog's title ("Add options from records").
 * @param types The record types offered, each with its plural or singular label.
 * @param initialType The type shown first; the first of `types` when left out.
 * @param multiple Whether several records, of one type or of several, can be chosen; with false, choosing another record replaces the first.
 * @param present The records that are chosen already, as `type:id`; they are shown unavailable.
 * @param saveLabel The primary button's text for the number chosen ("Add 3 options").
 * @param error The message of the last refused attempt.
 * @param onChoose Receives the chosen records.
 * @param onCancel Closes the dialog.
 * @param tables Injectable calls (stories pass fakes).
 */
export function RecordPickerDialog({
  projectId, title, types, initialType, multiple = true, present, saveLabel, error, onChoose, onCancel, tables = recordTablesApi,
}: {
  projectId: string;
  title: string;
  types: { type: string; label: string }[];
  initialType?: string;
  multiple?: boolean;
  present?: ReadonlySet<string>;
  saveLabel: (count: number) => string;
  error?: string | null;
  onChoose: (records: PickedRecord[]) => void;
  onCancel: () => void;
  tables?: RecordTablesApi;
}) {
  const strings = useStrings();
  const text = strings.recordPicker;
  const { listed } = useRecordCode();
  const [type, setType] = useState(initialType ?? types[0]?.type ?? "");
  const [search, setSearch] = useState("");
  const [asked, setAsked] = useState("");
  const [status, setStatus] = useState("");
  const [chosen, setChosen] = useState<Map<string, Row>>(new Map());
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [sort, setSort] = useState<SortState | null>(null);
  const [limit, setLimit] = useState(PAGE);
  const tagFilter = useTagFilter(false);
  const scope = useProjectScope(projectId);

  const filters = addSharedListFilters(new URLSearchParams(), tagFilter, scope).toString();
  const shown = loaded !== null && loaded.key.startsWith(`${type}?`) ? loaded : null;
  const serverSearch = shown?.searchable ?? false;
  const key = `${type}?${filters}&${serverSearch ? asked : ""}`;
  const latest = useLatest({ tables, shown });

  useEffect(() => {
    const timer = setTimeout(() => setAsked(search.trim()), SEARCH_PAUSE_MS);
    return () => clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    if (!type) return undefined;
    let active = true;
    const { tables: calls, shown: before } = latest.current;
    const params = new URLSearchParams(filters);
    if (serverSearch && asked) params.set("search", asked);
    Promise.all([
      calls.grid(projectId, type, params.toString()),
      before ? Promise.resolve(before.searchable) : calls.columns({ projectId }, type).then((c) => c.filter_params.includes("search")),
    ]).then(([data, searchable]) => {
      if (!active) return;
      setLoaded({ key, data, searchable });
      setFailure(null);
    }).catch((err) => {
      if (active) setFailure(toErrorMessage(err, text.loadFailed));
    });
    return () => { active = false; };
  }, [projectId, type, filters, asked, serverSearch, key, attempt, latest, text.loadFailed]);

  const data = shown?.data ?? null;
  const rows = useMemo<Row[]>(() => (data?.rows ?? []).map((row) => ({
    type, id: row.id, code: row.code, own: row.project_id === projectId, title: row.cells[data?.title_column ?? ""] ?? "", status: row.cells.status ?? "",
  })), [data, type, projectId]);
  const statuses = [...new Set(rows.map((row) => row.status).filter(Boolean))].sort();
  const wanted = search.trim().toLocaleLowerCase();
  const matching = rows.filter((row) => (
    (status === "" || row.status === status)
    && (serverSearch || wanted === "" || `${listed(row.code, row.own)} ${row.title}`.toLocaleLowerCase().includes(wanted))
  ));
  const ordered = sortRows(matching, sort, { code: (r) => r.code, title: (r) => r.title, status: (r) => r.status });
  const isPresent = (row: Row) => present?.has(`${type}:${row.id}`) ?? false;

  function choose(next: Set<string>) {
    const byId = new Map(rows.map((row) => [row.id, row]));
    const added = [...next].filter((id) => !chosen.has(id));
    const kept = multiple ? [...next] : added.slice(-1);
    setChosen(new Map(kept.flatMap((id) => {
      const row = chosen.get(id) ?? byId.get(id);
      return row ? [[id, row] as const] : [];
    })));
  }

  function changeType(next: string) {
    setType(next);
    setStatus("");
    setLimit(PAGE);
  }

  const active: ActiveFilter[] = [
    ...(status ? [{ key: "status", label: `${text.status}: ${status}`, onRemove: () => setStatus("") }] : []),
    ...(tagFilter.active ? [{
      key: "shared", label: text.organisingFilters,
      onRemove: () => {
        tagFilter.setTags([]); tagFilter.setComponents([]); tagFilter.setCategories([]); tagFilter.setReferenceSystems([]);
        tagFilter.setReferenceKey(""); tagFilter.setRecordFilters([]);
      },
    }] : []),
  ];

  return (
    <Modal title={title} onClose={onCancel} size="lg" dirty={chosen.size > 0}>
      <div className="stack">
        <LabeledSelect
          label={text.type} helpNotNeeded placeholder={null} fixedWidth="18rem" value={type} onChange={changeType}
          options={types.map((t) => ({ value: t.type, label: t.label }))}
        />
        {failure && <LoadFailed message={failure} onRetry={() => { setFailure(null); setAttempt((n) => n + 1); }} />}
        {!failure && data === null && <Spinner />}
        {!failure && data !== null && (
          <FilteredList
            sectionKey="record-picker" total={data.total} matching={matching.length} search={search} onSearchChange={setSearch}
            searchPlaceholder={text.search} activeFilters={active}
            filters={(
              <>
                {statuses.length > 1 && (
                  <FilterSelect
                    label={text.status} value={status} onChange={setStatus} allLabel={text.allStatuses}
                    options={statuses.map((s) => ({ value: s, label: s }))}
                  />
                )}
                <ProjectScopeFilter scope={scope} />
                <TagFilterField projectId={projectId} artefactType={type} filter={tagFilter} />
              </>
            )}
          >
            {data.truncated && <Notice>{text.truncated(data.rows.length, data.total)}</Notice>}
            <DirectoryTable
              ariaLabel={text.records} rows={ordered.slice(0, limit)} rowKey={(row) => row.id} sort={sort}
              onSort={(column) => setSort(cycleSort(sort, column))} total={ordered.length} onLoadMore={() => setLimit((n) => n + PAGE)}
              emptyState={<p className="text-muted">{rows.length === 0 && !wanted && !tagFilter.active ? text.none : text.noMatch}</p>}
              selection={{
                selected: new Set(chosen.keys()), onChange: choose, label: (row) => text.choose(row.code), selectable: (row) => !isPresent(row),
                notSelectableReason: text.present, allLabel: text.chooseAll,
              }}
              columns={[
                { key: "code", label: text.code, sortable: true, render: (row) => listed(row.code, row.own) },
                { key: "title", label: text.title, sortable: true, render: (row) => <CellText lines={2}>{row.title}</CellText> },
                { key: "status", label: text.status, sortable: true, render: (row) => row.status || "–" },
              ]}
            />
          </FilteredList>
        )}
        <FormActions
          error={error} onCancel={onCancel} saveLabel={saveLabel(chosen.size)} saveDisabled={chosen.size === 0}
          onSave={() => onChoose([...chosen.values()].map((row) => ({ type: row.type, id: row.id, code: listed(row.code, row.own), title: row.title })))}
        />
      </div>
    </Modal>
  );
}
