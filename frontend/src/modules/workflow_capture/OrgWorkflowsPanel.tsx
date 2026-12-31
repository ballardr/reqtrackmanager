/**
 * Module: modules/workflow_capture/OrgWorkflowsPanel
 *
 * The organisation's own workflows, on Org Resources: ways of working every project of the organisation may read. A
 * sortable table in a `FilteredList`, with "New workflow" for an Organisation Workflow Author and Export, Import and Import BPMN file
 * in its actions menu; a row opens the organisation's workflow page. Every member reads the list; the server enforces the
 * role on every change.
 */
import { useCallback, useEffect, useMemo, useState } from "react";

import { DirectoryTable } from "../../components/DirectoryTable";
import { FilterCheckbox } from "../../components/FilterPanel";
import { FilteredList } from "../../components/FilteredList";
import { ListActions, ListActionsMenu, ListMenuItems } from "../../components/ListActions";
import { SortField } from "../../components/SortField";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import { addSortParams, useListSort } from "../../hooks/useListSort";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { useUnfilteredTotal } from "../../hooks/useUnfilteredTotal";
import { sortRows } from "../../utils/sortRows";
import { workflowApi, type WorkflowApi, type WorkflowScope } from "./api";
import { NewWorkflowButton } from "./NewWorkflow";
import { useBpmnImport } from "./useBpmnImport";
import type { Workflow } from "./types";
import { workflowColumns } from "./workflowColumns";
import { WorkflowTypeFilter } from "./WorkflowTypeFilter";
import { useWorkflowVersionRows } from "./useWorkflowVersionRows";
import { WORKFLOW_SORT_KEYS, workflowSortValues } from "./workflowSort";

/**
 * @param orgId The organisation whose own workflows are listed.
 * @param client The API to use; defaults to the live one (a story injects its own).
 */
export function OrgWorkflowsPanel({ orgId, client = workflowApi }: { orgId: string; client?: WorkflowApi }) {
  const [workflows, setWorkflows] = useState<Workflow[] | null>(null);
  const [includeArchived, setIncludeArchived] = useState(false);
  const [search, setSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState<string[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const reload = useCallback(() => setRefresh((n) => n + 1), []);
  const listSort = useListSort("org_workflows", WORKFLOW_SORT_KEYS, "unique_code", true);
  const importScope = useMemo<WorkflowScope>(() => ({ kind: "org", organizationId: orgId }), [orgId]);
  const bpmnImport = useBpmnImport(importScope, client);

  useEffect(() => {
    let live = true;
    client.list({ kind: "org", organizationId: orgId }, { include_archived: includeArchived, search: search || undefined, types: typeFilter })
      .then((rows) => {
        if (!live) return;
        setWorkflows(rows);
        setLoadError(null);
      })
      .catch((err) => { if (live) setLoadError(toErrorMessage(err, "Could not load the organisation's workflows.")); });
    return () => { live = false; };
  }, [client, orgId, includeArchived, search, typeFilter, refresh]);

  const versionRows = useWorkflowVersionRows({
    client,
    scopeOf: () => ({ kind: "org", organizationId: orgId }),
    hrefOf: (w) => `/orgs/${orgId}/modules/workflow_capture/workflows/${w.id}`,
  });
  const columns = workflowColumns(versionRows.expansion, workflows ?? []);
  const narrowed = Boolean(search) || includeArchived || typeFilter.length > 0;
  const chosen = useOptionalColumns("workflows_org_list", columns, { empty: workflows?.length === 0 && !narrowed });
  const matching = workflows?.length ?? 0;
  const total = useUnfilteredTotal(matching, narrowed);
  if (loadError) return <p role="alert" style={{ color: "var(--color-danger)" }}>{loadError}</p>;
  if (workflows === null) return <Spinner />;

  const exportFilters = new URLSearchParams();
  if (search) exportFilters.set("search", search);
  if (includeArchived) exportFilters.set("include_archived", "true");
  typeFilter.forEach((name) => exportFilters.append("type", name));
  addSortParams(exportFilters, listSort.sort);

  return (
    <FilteredList
      sectionKey="workflows.org-list"
      total={total}
      matching={matching}
      search={search}
      onSearchChange={setSearch}
      searchPlaceholder="Search workflows…"
      searchAriaLabel="Search workflows"
      activeFilters={[
        ...typeFilter.map((name) => ({
          key: `type:${name}`, label: `Type: ${name}`, onRemove: () => setTypeFilter(typeFilter.filter((n) => n !== name)),
        })),
        ...(includeArchived ? [{ key: "archived", label: "Show ended", onRemove: () => setIncludeArchived(false) }] : []),
      ]}
      filters={
        <>
          <WorkflowTypeFilter scope={importScope} chosen={typeFilter} onChange={setTypeFilter} />
          <SortField list={listSort} columns={columns} codeKey="unique_code" />
          <FilterCheckbox label="Show ended" checked={includeArchived} onChange={setIncludeArchived} />
        </>
      }
      toolbar={
        <>
          <ListActionsMenu>
            <ListMenuItems items={bpmnImport.items} />
            <ListActions organizationId={orgId} recordType="workflow" filters={exportFilters.toString()} onImported={reload} />
          </ListActionsMenu>
          {chosen.chooser}
          <NewWorkflowButton scope={{ kind: "org", organizationId: orgId }} onCreated={reload} client={client} />
        </>
      }
    >
      <DirectoryTable
        ariaLabel="Organisation workflows"
        columns={chosen.columns}
        rows={sortRows(workflows, listSort.sort, workflowSortValues)}
        sort={listSort.sort}
        onSort={listSort.onHeaderSort}
        rowKey={(w) => w.id}
        rowHref={(w) => `/orgs/${orgId}/modules/workflow_capture/workflows/${w.id}`}
        rowDetails={versionRows.rowDetails}
        emptyState={
          <p className="text-muted">
            {search ? "No workflows match the search." : "The organisation has no workflows of its own yet."}
          </p>
        }
      />
      {bpmnImport.dialog}
    </FilteredList>
  );
}
