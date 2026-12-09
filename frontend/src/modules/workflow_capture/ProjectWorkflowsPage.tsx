/**
 * Module: modules/workflow_capture/ProjectWorkflowsPage
 *
 * The project's workflows (`/projects/:projectId/modules/workflow_capture`): a filtered, sortable table with "New
 * workflow" for an author and Export, Import and Import BPMN file in its actions menu. A row opens `WorkflowDetailPage` in the row's own
 * project. The organisation's own workflows are listed on Org Resources (`OrgWorkflowsPanel`).
 */
import { useMemo, useState } from "react";
import { useParams } from "react-router-dom";

import { rowProjectId } from "../../api/projectScope";
import { DirectoryTable } from "../../components/DirectoryTable";
import { FilterCheckbox, FilterPanel } from "../../components/FilterPanel";
import { FilterSelect } from "../../components/FilterSelect";
import { ListPageLayout } from "../../components/ListPageLayout";
import { ProjectScopeFilter } from "../../components/ProjectScopeFilter";
import { SortField } from "../../components/SortField";
import { Spinner } from "../../components/Spinner";
import { TagFilterField } from "../../components/TagFilterField";
import { useStrings } from "../../context/TerminologyContext";
import { toErrorMessage } from "../../context/ToastContext";
import { addSortParams, useListSort } from "../../hooks/useListSort";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { useProjectScope } from "../../hooks/useProjectScope";
import { useTagFilter } from "../../hooks/useTagFilter";
import { useUrlChoice, useUrlFlag, useUrlText } from "../../hooks/useUrlFilter";
import { labelOptions } from "../../utils/labelOptions";
import { addSharedListFilters } from "../../utils/listFilterParams";
import { sortRows } from "../../utils/sortRows";
import { workflowApi, type WorkflowScope } from "./api";
import { WORKFLOW_HELP } from "./help";
import { NewWorkflowButton } from "./NewWorkflow";
import { useBpmnImport } from "./useBpmnImport";
import {
  PERSPECTIVE_LABEL, WORKFLOW_STATUS_LABEL, type Perspective, type Workflow, type WorkflowStatus,
} from "./types";
import { workflowColumns } from "./workflowColumns";
import { WORKFLOW_SORT_KEYS, workflowSortValues } from "./workflowSort";

export function ProjectWorkflowsPage() {
  const strings = useStrings();
  const { projectId } = useParams<{ projectId: string }>();
  const [workflows, setWorkflows] = useState<Workflow[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  // Filters live in the URL so the list comes back as it was left after a visit to a record.
  const [search, setSearch] = useUrlText("q");
  const [statusFilter, setStatusFilter] = useUrlChoice("status", Object.keys(WORKFLOW_STATUS_LABEL) as WorkflowStatus[]);
  const [perspective, setPerspective] = useUrlChoice("perspective", Object.keys(PERSPECTIVE_LABEL) as Perspective[]);
  const [includeArchived, setIncludeArchived] = useUrlFlag("archived");
  const listSort = useListSort("workflows", WORKFLOW_SORT_KEYS, "unique_code");
  const tagFilter = useTagFilter();
  const projectScope = useProjectScope(projectId);
  const importScope = useMemo<WorkflowScope>(() => ({ kind: "project", projectId: projectId ?? "" }), [projectId]);

  async function reload() {
    if (!projectId) return;
    try {
      setWorkflows(await workflowApi.list({ kind: "project", projectId }, {
        search: search || undefined,
        status: statusFilter || undefined,
        perspective: perspective || undefined,
        include_archived: includeArchived,
        ...tagFilter.listFilters,
        project_scope: projectScope.scope,
      }));
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, "Workflow Capture is not enabled for this project, or you do not have access to it."));
    }
  }

  useLoadOnChange(reload, [projectId, search, statusFilter, perspective, includeArchived, tagFilter.query, projectScope.scope]);

  /** The list's filters by the names its export takes. */
  function filterParams(): URLSearchParams {
    const params = new URLSearchParams();
    if (statusFilter) params.set("status", statusFilter);
    if (perspective) params.set("perspective", perspective);
    if (search) params.set("search", search);
    if (includeArchived) params.set("include_archived", "true");
    addSharedListFilters(params, tagFilter, projectScope);
    addSortParams(params, listSort.sort);
    return params;
  }

  const bpmnImport = useBpmnImport(importScope);
  const columns = workflowColumns();
  const shown = useOptionalColumns("workflows_list", columns, {
    projectId: projectId ?? "", artefactType: "workflow", rows: workflows, rowId: (w) => w.id,
  });

  if (!projectId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (workflows === null) return <Spinner />;

  const filtered = Boolean(search || statusFilter || perspective || tagFilter.query);
  return (
    <div className="container stack">
      <ListPageLayout
        title="Workflows"
        actions={<NewWorkflowButton scope={{ kind: "project", projectId }} onCreated={() => void reload()} />}
        columnChooser={shown.chooser}
        menuItems={bpmnImport.items}
        records={{ projectId, recordType: "workflow", filters: filterParams().toString(), onImported: reload }}
        filter={
          <FilterPanel
            sectionKey="workflows.list" total={workflows.length}
            search={search} onSearchChange={setSearch} searchPlaceholder="Search workflows…" searchAriaLabel="Search workflows"
          >
            <FilterSelect
              label={strings.filters.status} help={WORKFLOW_HELP.status} value={statusFilter} onChange={setStatusFilter}
              allLabel="All statuses" options={labelOptions(WORKFLOW_STATUS_LABEL)}
            />
            <FilterSelect
              label="Perspective" help={WORKFLOW_HELP.perspective} value={perspective} onChange={setPerspective}
              allLabel="Current and proposed" options={labelOptions(PERSPECTIVE_LABEL)}
            />
            <ProjectScopeFilter scope={projectScope} />
            <TagFilterField projectId={projectId} artefactType="workflow" filter={tagFilter} />
            <SortField list={listSort} columns={columns} codeKey="unique_code" />
            <FilterCheckbox label="Show archived" checked={includeArchived} onChange={setIncludeArchived} />
          </FilterPanel>
        }
      >
        <DirectoryTable
          ariaLabel="Workflows"
          columns={shown.columns}
          rows={sortRows(workflows, listSort.sort, workflowSortValues)}
          sort={listSort.sort}
          onSort={listSort.onHeaderSort}
          rowKey={(w) => w.id}
          placements={{ projectId, artefactType: "workflow", rowId: (w) => w.id }}
          rowHref={(w) => `/projects/${rowProjectId(w, projectId)}/modules/workflow_capture/${w.id}`}
          emptyState={
            <p className="text-muted">
              {filtered
                ? "No workflows match these filters."
                : "No workflows recorded for this project yet."}
            </p>
          }
        />
      </ListPageLayout>
      {bpmnImport.dialog}
    </div>
  );
}
