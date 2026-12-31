/**
 * Module: components/GroupHistoryPanel
 *
 * The change history of a group, or of every group of an organisation: one row per recorded change (the group created,
 * renamed or deleted, a member or manager added or removed, a role granted or revoked, the directory settings changed),
 * newest first, with who made it and how it came about, filtered by period, kind and person and exported as CSV.
 *
 * Responsibilities:
 * - Read a page from the history address it is given and more with "Show more"; the server filters, orders and pages.
 * - Offer the period, kind and person filters, name the people of a restored filter and download the filtered history.
 * - Word each change from its recorded identifiers (`describeChange`), naming the person or group it concerns with the
 *   shared `PrincipalBadge`, so a deleted or erased principal reads the same way here as everywhere.
 *
 * Design decisions: one component draws the history of one organisation group, one project group and the whole
 * organisation (`showGroup` adds the Group column and keeps deleted groups readable). It holds its filters locally: it
 * is embedded in a panel or a tab that owns the address. Only the Time column orders the list, because the history is an
 * event log read in sequence. Calls are injectable (`api`) so stories stay off the network.
 *
 * Dependencies: `api/groupHistory`, `DirectoryTable`, `FilterPanel`, `PeriodFilter`, `PrincipalListField`,
 * `ListExportMenu`, `PrincipalBadge`, `useOptionalColumns`.
 */
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { groupHistoryApi, type GroupHistoryApi, type GroupHistoryQuery } from "../api/groupHistory";
import type { GroupHistoryCategory, GroupHistoryEntry, Principal, PrincipalRef } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { useOptionalColumns } from "../hooks/useOptionalColumns";
import { periodRange, type PeriodKey } from "../utils/historyPeriod";
import { Badge } from "./Badge";
import { CellText } from "./CellText";
import { DirectoryTable, type DirectoryColumn } from "./DirectoryTable";
import { FilterField } from "./FilterPanel";
import { FilteredList, type ActiveFilter } from "./FilteredList";
import { ListExportMenu } from "./ListExportMenu";
import { LoadFailed } from "./LoadFailed";
import { MultiSelectDropdown } from "./MultiSelectDropdown";
import { PeriodFilter } from "./PeriodFilter";
import { periodFilterChips } from "./periodFilterChips";
import { PrincipalBadge } from "./PrincipalBadge";
import { PrincipalListField } from "./PrincipalListField";
import { Spinner } from "./Spinner";

const PAGE_SIZE = 20;
const KINDS: GroupHistoryCategory[] = ["membership", "managers", "roles", "settings"];
const PERSON_KINDS = ["user"] as const;

/** The name a group is shown under: its last recorded name, or a marker once it has been deleted and never named. */
function groupLabel(entry: GroupHistoryEntry, unnamed: string, deleted: string): string {
  return entry.group_name ?? (entry.group_exists ? unnamed : deleted);
}

/** The `name` of a recorded `{ name }` value, or an empty string. */
function nameOf(value: unknown): string {
  return value && typeof value === "object" && typeof (value as { name?: unknown }).name === "string"
    ? (value as { name: string }).name
    : "";
}

/** A recorded value of the directory settings, as a sentence part. */
function syncPhrase(value: unknown, strings: ReturnType<typeof useStrings>["groupHistory"]["changes"]): string {
  const name = value && typeof value === "object" ? (value as { idp_synced_group_name?: unknown }).idp_synced_group_name : null;
  return typeof name === "string" && name ? strings.syncName(name) : strings.syncNone;
}

/**
 * The words of one change, with the person or group it names drawn as a badge after them.
 *
 * @param entry The recorded change.
 * @param strings The history wording.
 * @returns The sentence for the Change column.
 */
function describeChange(entry: GroupHistoryEntry, strings: ReturnType<typeof useStrings>["groupHistory"]): ReactNode {
  const words = strings.changes;
  const inProject = entry.project_name && entry.group_kind === "org_group" ? ` ${words.inProject(entry.project_name)}` : "";
  const named = entry.member
    ? <> <PrincipalBadge principal={entry.member} /></>
    : entry.member_project_name ? <> {words.sourceProject(entry.member_project_name)}</> : null;
  switch (entry.change) {
    case "created": return words.created;
    case "deleted": return words.deleted;
    case "renamed": return words.renamed(nameOf(entry.before), nameOf(entry.after));
    case "settings_changed": return `${words.settings_changed}: ${syncPhrase(entry.after, words)}`;
    case "member_added": return <>{words.member_added}{named}</>;
    case "member_removed": return <>{words.member_removed}{named}</>;
    case "manager_added": return <>{words.manager_added}{named}</>;
    case "manager_changed": {
      const after = entry.after as { may_appoint?: boolean } | null;
      return <>{words.manager_changed}{named} ({after?.may_appoint ? words.mayAppoint : words.mayNotAppoint})</>;
    }
    case "manager_removed": return <>{words.manager_removed}{named}</>;
    case "role_granted": return `${words.role_granted(entry.role_label ?? "")}${inProject}`;
    case "role_revoked": return `${words.role_revoked(entry.role_label ?? "")}${inProject}`;
    default: return entry.change;
  }
}

/**
 * @param basePath The history address (`api/groupHistory` builds it for a group or an organisation).
 * @param organizationId The organisation, to search and name people.
 * @param showGroup Add the Group column, for the history of every group.
 * @param refreshKey Any value that changes when the group changes (its member count); the history is read again.
 * @param api The calls (the live ones by default).
 */
export function GroupHistoryPanel({
  basePath,
  organizationId,
  showGroup = false,
  refreshKey = "",
  api = groupHistoryApi,
}: {
  basePath: string;
  organizationId: string;
  showGroup?: boolean;
  refreshKey?: string;
  api?: GroupHistoryApi;
}) {
  const allStrings = useStrings();
  const strings = allStrings.groupHistory;

  const [period, setPeriod] = useState<PeriodKey | "">("");
  const [since, setSince] = useState("");
  const [until, setUntil] = useState("");
  const [kinds, setKinds] = useState<string[]>([]);
  const [people, setPeople] = useState<Principal[]>([]);
  const [oldestFirst, setOldestFirst] = useState(false);

  const [entries, setEntries] = useState<GroupHistoryEntry[] | null>(null);
  const [total, setTotal] = useState(0);
  const [failed, setFailed] = useState(false);

  /** The filters as the query the page and the export both send. */
  const query = useCallback((): GroupHistoryQuery => {
    const range = periodRange(period, since, until);
    return {
      since: range.since, until: range.until, categories: kinds, people: people.map((person) => person.id), oldestFirst,
    };
  }, [period, since, until, kinds, people, oldestFirst]);

  // A response is applied only if it still answers the latest filter change by the time it resolves.
  const generation = useRef(0);

  async function load(offset: number) {
    const asked = offset === 0 ? ++generation.current : generation.current;
    try {
      const page = await api.page(basePath, query(), offset, PAGE_SIZE);
      if (asked !== generation.current) return;
      setEntries((previous) => (offset > 0 && previous ? [...previous, ...page.entries] : page.entries));
      setTotal(page.total);
      setFailed(false);
    } catch {
      if (asked === generation.current) setFailed(true);
    }
  }

  useLoadOnChange(() => load(0), [basePath, period, since, until, kinds.join(","), people.map((p) => p.id).join(","), oldestFirst, refreshKey]);

  // Chips added from the search carry only an id; the server names them.
  const unnamed = people.filter((person) => person.label === "…").map((person) => person.id).join(",");
  useEffect(() => {
    if (!unnamed) return;
    let cancelled = false;
    api.people(organizationId, unnamed.split(",")).then(
      (found) => !cancelled && setPeople((current) => current.map((person) => found.find((f) => f.id === person.id) ?? person)),
      () => undefined,
    );
    return () => {
      cancelled = true;
    };
  }, [api, organizationId, unnamed]);

  const columns: DirectoryColumn<GroupHistoryEntry>[] = [
    {
      key: "time", label: strings.columnTime, sortable: true, minWidth: "10rem",
      render: (entry) => <time dateTime={entry.timestamp}>{new Date(entry.timestamp).toLocaleString()}</time>,
    },
    ...(showGroup
      ? [{
        key: "group", label: strings.columnGroup, optional: true,
        render: (entry: GroupHistoryEntry) => (
          <CellText lines={2}>
            {groupLabel(entry, strings.unnamedGroup, strings.deletedGroup)}
            {!entry.group_exists && <> <Badge>{strings.deletedGroup}</Badge></>}
          </CellText>
        ),
      } satisfies DirectoryColumn<GroupHistoryEntry>]
      : []),
    {
      key: "change", label: strings.columnChange,
      render: (entry) => <div data-stress-row>{describeChange(entry, strings)}</div>,
    },
    {
      key: "source", label: strings.columnSource, optional: true, defaultHidden: true,
      render: (entry) => <CellText lines={2}>{strings.sources[entry.source] ?? entry.source}</CellText>,
    },
    {
      key: "by", label: strings.columnBy,
      render: (entry) => (entry.actor
        ? <PrincipalBadge principal={entry.actor} />
        : <span className="text-muted">{strings.noActor}</span>),
    },
  ];
  const filtered = Boolean(period || kinds.length || people.length);
  const shown = useOptionalColumns(showGroup ? "group_history_all" : "group_history", columns, { empty: entries?.length === 0 && !filtered });

  const filterChips: ActiveFilter[] = [
    ...periodFilterChips(period, () => { setPeriod(""); setSince(""); setUntil(""); }),
    ...(kinds.length > 0
      ? [{ key: "kinds", label: `${strings.kind}: ${kinds.map((kind) => strings.kinds[kind]).join(", ")}`, onRemove: () => setKinds([]) }]
      : []),
    ...(people.length > 0
      ? [{ key: "people", label: `${strings.person}: ${people.map((person) => person.label).join(", ")}`, onRemove: () => setPeople([]) }]
      : []),
  ];
  function clearFilters() {
    setPeriod("");
    setSince("");
    setUntil("");
    setKinds([]);
    setPeople([]);
  }

  if (failed && entries === null) {
    return <LoadFailed message={allStrings.requestFailure.loadFailed(strings.loadFailed)} onRetry={() => { setFailed(false); void load(0); }} />;
  }

  return (
    <div className="stack">
      <FilteredList
        sectionKey={showGroup ? "groupHistoryAllFilters" : "groupHistoryFilters"} total={total} matching={total}
        activeFilters={filterChips} onClearFilters={clearFilters}
        toolbar={(
          <>
            <ListExportMenu
              label={strings.exportLabel} note={strings.exportNote} kinds={["csv"]}
              exportFile={() => api.exportFile(basePath, query())}
            />
            {shown.chooser}
          </>
        )}
        filters={(
          <>
            <PeriodFilter period={period} since={since} until={until} onPeriod={setPeriod} onSince={setSince} onUntil={setUntil} />
            <FilterField label={strings.kind} help={strings.help.kind}>
              <MultiSelectDropdown
                triggerLabel={strings.kind} emptyLabel={strings.allKinds} summaryLimit={2}
                options={KINDS.map((kind) => ({
                  value: kind, label: strings.kinds[kind], optionLabel: strings.kinds[kind], checked: kinds.includes(kind),
                  onToggle: () => setKinds(kinds.includes(kind) ? kinds.filter((k) => k !== kind) : [...kinds, kind]),
                }))}
              />
            </FilterField>
            <PrincipalListField
              label={strings.person} ariaLabel={strings.personAriaLabel} help={strings.help.person}
              values={people} orgUsers={[]} organizationId={organizationId} kinds={PERSON_KINDS}
              emptyText={strings.personEmpty}
              onChange={(refs: PrincipalRef[]) => setPeople(refs.map((ref) => people.find((p) => p.id === ref.id)
                ?? { type: "user", id: ref.id, label: "…", member_count: null, exists: true }))}
            />
          </>
        )}
      >
      {entries === null ? <Spinner /> : (
        <DirectoryTable
          ariaLabel={strings.tableLabel}
          columns={shown.columns}
          rows={entries}
          rowKey={(entry) => entry.id}
          sort={{ key: "time", direction: oldestFirst ? "asc" : "desc" }}
          onSort={() => setOldestFirst(!oldestFirst)}
          total={total}
          onLoadMore={() => void load(entries.length)}
          emptyState={(
            <div className="stack" style={{ alignItems: "flex-start" }}>
              <p className="text-muted" style={{ margin: 0 }}>{filtered ? strings.emptyFiltered : strings.empty}</p>
              {filtered && <button type="button" className="btn" onClick={clearFilters}>{strings.clearFilters}</button>}
            </div>
          )}
        />
      )}
      </FilteredList>
    </div>
  );
}
