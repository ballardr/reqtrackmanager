/**
 * Module: components/OrgAuditLogPanel
 *
 * The Audit log section of Organisation Administration: the organisation's configuration and control events, newest
 * first, filtered by period, type, action and person or group, each opened in full, and exported as CSV.
 *
 * Responsibilities:
 * - Read a page from `GET /orgs/{id}/audit-log` with the filters and the sort, and more with "Show more".
 * - Offer the filter choices the log holds (`/facets`), name the people of a restored filter (`/actors`) and download
 *   the filtered log (`/export`).
 * - Open one event in `AuditEventDetailModal`.
 *
 * Design decisions: the server filters, sorts and pages, so the cost follows the page. Every filter and the sort are in
 * the address (`hooks/useUrlFilter`); a local period becomes UTC instants in the browser (`utils/historyPeriod`). The
 * filter panel is a bar above the table, as for the other wide tables of this administration page.
 *
 * Dependencies: `DirectoryTable`, `FilterPanel`, `PeriodFilter`, `PrincipalListField`, `ListExportMenu`.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "../api/client";
import {
  activityActionLabel, activityEntityLabel, sentenceCase, type OrgAuditEntry, type OrgAuditFacets, type Principal,
  type PrincipalRef,
} from "../api/types";
import { useOrgLabelCapitalized } from "../context/BrandingContext";
import { useStrings } from "../context/TerminologyContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { useOptionalColumns } from "../hooks/useOptionalColumns";
import { useTerminology } from "../hooks/useTerminology";
import { useUrlChoice, useUrlList, useUrlSort, useUrlText } from "../hooks/useUrlFilter";
import { PERIOD_KEYS, periodRange } from "../utils/historyPeriod";
import { AuditEventDetailModal } from "./AuditEventDetailModal";
import { Badge } from "./Badge";
import { CellText } from "./CellText";
import { DirectoryTable, type DirectoryColumn } from "./DirectoryTable";
import { FilterField } from "./FilterPanel";
import { FilteredList, type ActiveFilter } from "./FilteredList";
import { ListExportMenu } from "./ListExportMenu";
import { LoadFailed } from "./LoadFailed";
import { MultiSelectDropdown, type MultiSelectOption } from "./MultiSelectDropdown";
import { PeriodFilter } from "./PeriodFilter";
import { periodFilterChips } from "./periodFilterChips";
import { PrincipalListField } from "./PrincipalListField";
import { Spinner } from "./Spinner";

const PAGE_SIZE = 30;
const SORT_KEYS = ["time", "type", "action", "subject", "project", "person"] as const;
const ACTOR_KINDS = ["user", "org_group"] as const;

/** `type:id` of a principal, the form the API and the address both use. */
const principalKey = (ref: PrincipalRef) => `${ref.type}:${ref.id}`;

/** The checkbox options of a filter over the values the log holds, keeping a chosen value the log does not list. */
function choices(
  values: string[], chosen: string[], label: (value: string) => string, set: (next: string[]) => void,
): MultiSelectOption[] {
  return [...new Set([...values, ...chosen])]
    .map((value) => ({ value, label: label(value) }))
    .sort((a, b) => a.label.localeCompare(b.label))
    .map(({ value, label: text }) => ({
      value, label: text, optionLabel: text, checked: chosen.includes(value),
      onToggle: () => set(chosen.includes(value) ? chosen.filter((item) => item !== value) : [...chosen, value]),
    }));
}

/**
 * @param orgId The organisation whose log is read.
 */
export function OrgAuditLogPanel({ orgId }: { orgId: string }) {
  const strings = useStrings();
  const text = strings.orgAuditLog;
  const orgLabelCap = useOrgLabelCapitalized();
  const terminology = useTerminology();

  const [period, setPeriod] = useUrlChoice("period", PERIOD_KEYS);
  const [since, setSince] = useUrlText("since");
  const [until, setUntil] = useUrlText("until");
  const [types, setTypes] = useUrlList("type");
  const [actions, setActions] = useUrlList("action");
  const [actors, setActors] = useUrlList("actor");
  const [sort, setSort] = useUrlSort(SORT_KEYS);
  const shownSort = sort ?? { key: "time" as const, direction: "desc" as const };

  const [entries, setEntries] = useState<OrgAuditEntry[] | null>(null);
  const [total, setTotal] = useState(0);
  const [failed, setFailed] = useState(false);
  const [facets, setFacets] = useState<OrgAuditFacets | null>(null);
  const [actorLabels, setActorLabels] = useState<Record<string, Principal>>({});
  const [opened, setOpened] = useState<OrgAuditEntry | null>(null);
  const base = `/api/v1/orgs/${orgId}/audit-log`;

  /** The filters and sort as the query the list and the export both send (no paging). */
  const query = useCallback((): URLSearchParams => {
    const params = new URLSearchParams();
    const range = periodRange(period, since, until);
    if (range.since) params.set("since", range.since);
    if (range.until) params.set("until", range.until);
    types.forEach((type) => params.append("entity_type", type));
    actions.forEach((action) => params.append("action", action));
    actors.forEach((actor) => params.append("actor", actor));
    if (sort) {
      params.set("sort", sort.key);
      params.set("order", sort.direction);
    }
    return params;
  }, [period, since, until, types, actions, actors, sort]);

  // A response is applied only if it still answers the latest filter change by the time it resolves.
  const generation = useRef(0);

  async function load(offset: number) {
    const asked = offset === 0 ? ++generation.current : generation.current;
    const params = query();
    params.set("limit", String(PAGE_SIZE));
    params.set("offset", String(offset));
    try {
      const page = await api.getPage<OrgAuditEntry>(`${base}?${params.toString()}`);
      if (asked !== generation.current) return;
      setEntries((previous) => (offset > 0 && previous ? [...previous, ...page.items] : page.items));
      setTotal(page.total);
      setFailed(false);
    } catch {
      if (asked === generation.current) setFailed(true);
    }
  }

  useLoadOnChange(() => load(0), [orgId, period, since, until, types.join(","), actions.join(","), actors.join(","), sort?.key, sort?.direction]);

  useEffect(() => {
    let cancelled = false;
    api.get<OrgAuditFacets>(`${base}/facets`).then(
      (found) => !cancelled && setFacets(found),
      () => !cancelled && setFacets(null),
    );
    return () => {
      cancelled = true;
    };
  }, [base]);

  // The chips of the Person filter are named by the server, so a view restored from a link shows names.
  const actorsKey = actors.join(",");
  useEffect(() => {
    if (!actorsKey) return;
    let cancelled = false;
    const params = new URLSearchParams();
    actorsKey.split(",").forEach((actor) => params.append("actor", actor));
    api.get<Principal[]>(`${base}/actors?${params.toString()}`).then(
      (found) => !cancelled && setActorLabels(Object.fromEntries(found.map((principal) => [principalKey(principal), principal]))),
      () => undefined,
    );
    return () => {
      cancelled = true;
    };
  }, [base, actorsKey]);

  const typeLabel = (value: string) => activityEntityLabel(value, orgLabelCap, terminology);
  const actionLabel = (value: string) => sentenceCase(activityActionLabel(value));
  const actorValues: Principal[] = actors.map((key) => {
    const [type, id] = [key.slice(0, key.indexOf(":")), key.slice(key.indexOf(":") + 1)];
    return actorLabels[key] ?? { type: type as Principal["type"], id, label: "…", member_count: null, exists: true };
  });

  const columns: DirectoryColumn<OrgAuditEntry>[] = [
    {
      key: "time", label: text.columnTime, sortable: true, minWidth: "12rem",
      render: (entry) => <time dateTime={entry.timestamp}>{new Date(entry.timestamp).toLocaleString()}</time>,
    },
    { key: "type", label: text.columnType, sortable: true, optional: true, render: (entry) => <Badge>{typeLabel(entry.entity_type)}</Badge> },
    { key: "action", label: text.columnAction, sortable: true, render: (entry) => <CellText lines={2}>{actionLabel(entry.action)}</CellText> },
    {
      key: "subject", label: text.columnSubject, sortable: true, optional: true,
      render: (entry) => (entry.subject ? <CellText lines={2}>{entry.subject}</CellText> : <span className="text-muted">—</span>),
    },
    {
      key: "project", label: text.columnProject, sortable: true, optional: true,
      render: (entry) => (entry.project_name ? <CellText lines={2}>{entry.project_name}</CellText> : <span className="text-muted">—</span>),
    },
    {
      key: "person", label: text.columnPerson, sortable: true, optional: true,
      render: (entry) => (
        entry.actor_display_name
          ? <CellText maxWidth="14rem">{entry.actor_display_name}</CellText>
          : <span className="text-muted">{strings.history.unnamedActor}</span>
      ),
    },
  ];
  const filtered = Boolean(period || types.length || actions.length || actors.length);
  const shown = useOptionalColumns("org_audit_log", columns, { empty: entries?.length === 0 && !filtered });

  const filterChips: ActiveFilter[] = [
    ...periodFilterChips(period, () => { setPeriod(""); setSince(""); setUntil(""); }),
    ...(types.length > 0 ? [{ key: "types", label: `${text.type}: ${types.map(typeLabel).join(", ")}`, onRemove: () => setTypes([]) }] : []),
    ...(actions.length > 0 ? [{ key: "actions", label: `${text.action}: ${actions.map(actionLabel).join(", ")}`, onRemove: () => setActions([]) }] : []),
    ...(actors.length > 0 ? [{ key: "actors", label: `${strings.history.person}: ${actorValues.map((actor) => actor.label).join(", ")}`, onRemove: () => setActors([]) }] : []),
  ];
  function clearFilters() {
    setPeriod("");
    setSince("");
    setUntil("");
    setTypes([]);
    setActions([]);
    setActors([]);
  }

  if (failed && entries === null) {
    return <LoadFailed message={strings.requestFailure.loadFailed(text.loadFailed)} onRetry={() => { setFailed(false); void load(0); }} />;
  }

  return (
    <div className="stack">
      <FilteredList
        sectionKey="orgAuditLogFilters" total={facets?.total ?? total} matching={total}
        activeFilters={filterChips} onClearFilters={clearFilters}
        toolbar={(
          <>
            <ListExportMenu
              label={text.exportLabel} note={text.exportNote} kinds={["csv"]}
              exportFile={() => api.getForBlob(`${base}/export?${query().toString()}`)}
            />
            {shown.chooser}
          </>
        )}
        filters={(
          <>
            <PeriodFilter period={period} since={since} until={until} onPeriod={setPeriod} onSince={setSince} onUntil={setUntil} />
            <FilterField label={text.type} help={text.help.type}>
              <MultiSelectDropdown
                triggerLabel={text.type} emptyLabel={text.allTypes} summaryLimit={2} filterable
                options={choices(facets?.entity_types ?? [], types, typeLabel, setTypes)}
              />
            </FilterField>
            <FilterField label={text.action} help={text.help.action}>
              <MultiSelectDropdown
                triggerLabel={text.action} emptyLabel={text.allActions} summaryLimit={2} filterable
                options={choices(facets?.actions ?? [], actions, actionLabel, setActions)}
              />
            </FilterField>
            <PrincipalListField
              label={strings.history.person} ariaLabel={strings.history.personAriaLabel} help={text.help.person}
              values={actorValues} orgUsers={[]} organizationId={orgId} kinds={ACTOR_KINDS}
              emptyText={strings.history.personEmpty} onChange={(refs) => setActors(refs.map(principalKey))}
            />
          </>
        )}
      >
      {entries === null ? <Spinner /> : (
        <DirectoryTable
          ariaLabel={text.tableLabel}
          columns={shown.columns}
          rows={entries}
          rowKey={(entry) => entry.id}
          sort={shownSort}
          onSort={(key) => setSort({
            key: key as (typeof SORT_KEYS)[number],
            direction: shownSort.key === key && shownSort.direction === "asc" ? "desc" : "asc",
          })}
          onRowClick={setOpened}
          total={total}
          onLoadMore={() => void load(entries.length)}
          emptyState={(
            <div className="stack" style={{ alignItems: "flex-start" }}>
              <p className="text-muted" style={{ margin: 0 }}>{filtered ? text.emptyFiltered : text.empty}</p>
              {filtered && <button type="button" className="btn" onClick={clearFilters}>{text.clearFilters}</button>}
            </div>
          )}
        />
      )}
      </FilteredList>
      {opened && <AuditEventDetailModal entry={opened} onClose={() => setOpened(null)} />}
    </div>
  );
}
