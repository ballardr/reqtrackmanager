import { Plus } from "lucide-react";
import { RecordCode } from "../components/RecordCode";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import type { CollectedLink } from "../api/artefactLinks";
import { api } from "../api/client";
import type {
  ActionTypeDefinition,
  OrgUser,
  Project,
  RequirementAction,
  RequirementActionOutcome,
} from "../api/types";
import {
  actionOutcomeOf, actionResultsText, ENTITY_ACCENT_COLOR, REQUIREMENT_ACTION_OUTCOME_LABEL, REQUIREMENT_ACTION_OUTCOME_TONE,
  REQUIREMENT_ACTION_STATUS_LABEL,
} from "../api/types";
import { FilterBadge } from "../components/FilterBadge";
import { FilterCheckbox, FilterPanel } from "../components/FilterPanel";
import { FilterSelect } from "../components/FilterSelect";
import { ListPageLayout } from "../components/ListPageLayout";
import { PrincipalBadge } from "../components/PrincipalBadge";
import { CellText } from "../components/CellText";
import type { DirectoryColumn } from "../components/DirectoryTable";
import { RecordList } from "../components/RecordList";
import { useViewMode } from "../components/ViewToggle";
import { SortField } from "../components/SortField";
import { addSortParams, TIME_SORT_KEYS, useListSort } from "../hooks/useListSort";
import { useUrlChoice, useUrlFlag, useUrlText } from "../hooks/useUrlFilter";
import { sortRows, TIME_SORT_VALUES, type SortValue } from "../utils/sortRows";
import { Spinner } from "../components/Spinner";
import { toErrorMessage } from "../context/ToastContext";
import { t } from "../i18n/strings";
import { useCommitQuickLinks } from "../hooks/useCommitQuickLinks";
import { useCommitTags } from "../hooks/useCommitTags";
import { useCreatedToast } from "../hooks/useCreatedToast";
import { useMayCreateRecord } from "../hooks/useMayCreateRecord";
import { useProjectScope } from "../hooks/useProjectScope";
import { useOptionalColumns } from "../hooks/useOptionalColumns";
import { usePageListEmpty } from "../hooks/usePageListEmpty";
import { useTagFilter } from "../hooks/useTagFilter";
import { ProjectScopeFilter } from "../components/ProjectScopeFilter";
import { ProjectScopeLabel } from "../components/ProjectScopeLabel";
import { rowProjectId } from "../api/projectScope";
import { TagFilterField } from "../components/TagFilterField";
import { useRequestSequence } from "../hooks/useRequestSequence";
import { Badge } from "../components/Badge";
import { ActionFormModal, type NewActionValues } from "../components/ActionFormModal";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { addSharedListFilters } from "../utils/listFilterParams";

const strings = t();

const OUTCOME_OPTIONS: RequirementActionOutcome[] = ["pending", "completed", "failed"];

const ACTION_SORT_KEYS = ["unique_code", "title", "action_type", "outcome_status", "assignee", "due_date", ...TIME_SORT_KEYS] as const;

/**
 * Project-wide list of requirement actions (review/test/etc.). A `RequirementAction` has its own
 * project-scoped identity (it may link from several requirements or none), so this page is where they are
 * browsed and created. Filters mirror the backend's query parameters (`outcome_status`, `action_type_id`,
 * `include_archived`).
 */
export function ProjectActionsPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const mayCreate = useMayCreateRecord({ projectId }, "requirement_action");
  const commitQuickLinks = useCommitQuickLinks(projectId ?? "", "requirement_action");
  const commitTags = useCommitTags(projectId ?? "", "requirement_action");
  const announceCreated = useCreatedToast(projectId ?? "", "requirement_action");
  const tagFilter = useTagFilter();
  const projectScope = useProjectScope(projectId);
  const [actions, setActions] = useState<RequirementAction[] | null>(null);
  const [actionTypes, setActionTypes] = useState<ActionTypeDefinition[]>([]);
  const [orgUsers, setOrgUsers] = useState<OrgUser[]>([]);
  const [organizationId, setOrganizationId] = useState<string | undefined>(undefined);
  // Filters and sort live in the URL so the list comes back as it was left after a visit to a record.
  const [outcomeFilter, setOutcomeFilter] = useUrlChoice("outcome", Object.keys(REQUIREMENT_ACTION_OUTCOME_LABEL) as RequirementActionOutcome[]);
  const [typeFilter, setTypeFilter] = useUrlText("type");
  const [includeArchived, setIncludeArchived] = useUrlFlag("archived");
  // This list has no backend pagination at all (`routers/actions.py::list_actions` always returns every match), so
  // the already-loaded array is ordered client-side; the same sort goes to the export (`addSortParams`).
  const listSort = useListSort("actions", ACTION_SORT_KEYS, "unique_code");
  const viewMode = useViewMode("actions", "list");

  const [showNewForm, setShowNewForm] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  /** The list's filters, by the names its list request and the shared export both take. */
  function filterParams(): URLSearchParams {
    const params = new URLSearchParams();
    if (outcomeFilter) params.set("outcome_status", outcomeFilter);
    if (typeFilter) params.set("action_type_id", typeFilter);
    if (includeArchived) params.set("include_archived", "true");
    addSharedListFilters(params, tagFilter, projectScope);
    return params;
  }

  /** The list's filters and its sort, for the Export. */
  function exportParams(): URLSearchParams {
    return addSortParams(filterParams(), listSort.sort);
  }

  function listParams(): string {
    const qs = filterParams().toString();
    return qs ? `?${qs}` : "";
  }

  function toggleOutcomeFilter(outcome: RequirementActionOutcome) {
    setOutcomeFilter((current) => (current === outcome ? "" : outcome));
  }

  // A filter change starts a new load while the previous one may be in flight; the stale response must not overwrite the newer.
  const beginLoad = useRequestSequence();

  async function reload() {
    if (!projectId) return;
    const isLatest = beginLoad();
    setActions(null);
    const [types, list] = await Promise.all([
      api.get<ActionTypeDefinition[]>(`/api/v1/projects/${projectId}/action-types`),
      api.get<RequirementAction[]>(`/api/v1/projects/${projectId}/actions${listParams()}`),
    ]);
    if (!isLatest()) return;
    setActionTypes(types);
    setActions(list);
  }

  useLoadOnChange(reload, [projectId, outcomeFilter, typeFilter, includeArchived, tagFilter.query, projectScope.scope]);

  useEffect(() => {
    if (!projectId) return;
    (async () => {
      try {
        const project = await api.get<Project>(`/api/v1/projects/${projectId}`);
        setOrganizationId(project.organization_id);
        setOrgUsers(await api.get<OrgUser[]>(`/api/v1/orgs/${project.organization_id}/users`));
      } catch {
        // No org role reachable for this user — assignee names simply
        // fall back to raw user ids below.
      }
    })();
  }, [projectId]);

  async function createAction(values: NewActionValues, quickLinks: CollectedLink[], tags: string[]) {
    setCreateError(null);
    try {
      const created = await api.post<RequirementAction>(`/api/v1/projects/${projectId}/actions`, values);
      setShowNewForm(false);
      announceCreated(strings.actions.recordLabel, created);
      // The list is read after the links, tags and places exist: its Components and External references columns read the
      // page's rows once, so a read before they were applied showed the new row without them.
      try {
        await commitQuickLinks(created.id, quickLinks);
        await commitTags(created.id, tags);
      } finally {
        reload();
      }
    } catch (err) {
      setCreateError(toErrorMessage(err, strings.common.error));
    }
  }

  function actionTypeName(id: string) {
    return actionTypes.find((t2) => t2.id === id)?.name ?? "—";
  }

  /** What each sortable column and time key orders by, as a person reads it; a missing value sorts last. */
  const sortValues: Record<string, (action: RequirementAction) => SortValue> = {
    ...TIME_SORT_VALUES,
    unique_code: (a) => a.unique_code,
    title: (a) => a.title,
    action_type: (a) => actionTypeName(a.action_type_id),
    outcome_status: (a) => REQUIREMENT_ACTION_OUTCOME_LABEL[actionOutcomeOf(a.result_summary)],
    assignee: (a) => a.assignee?.label ?? null,
    due_date: (a) => a.due_date,
  };

  /** Every column the list can draw; the person chooses the optional ones. */
  const columns: DirectoryColumn<RequirementAction>[] = [
    {
      key: "unique_code", label: strings.actions.uniqueCode, sortable: true,
      render: (a) => <span className="text-muted"><RecordCode code={a.unique_code} ownerProjectCode={a.from_project_code} /></span>,
    },
    {
      key: "title", label: strings.actions.name, sortable: true,
      render: (a) => (
        <>
          <Link to={`/projects/${rowProjectId(a, projectId ?? "")}/actions/${a.id}`}><CellText lines={2}>{a.title}</CellText></Link>
          <ProjectScopeLabel row={a} />
          {a.status === "withdrawn" && <Badge className="badge-after">{REQUIREMENT_ACTION_STATUS_LABEL.withdrawn}</Badge>}
        </>
      ),
    },
    {
      key: "action_type", label: strings.actions.actionType, sortable: true, optional: true,
      render: (a) => <CellText lines={2} className="text-muted">{actionTypeName(a.action_type_id)}</CellText>,
    },
    {
      key: "outcome_status", label: strings.actions.outcome, sortable: true,
      render: (a) => {
        const outcome = actionOutcomeOf(a.result_summary);
        return (
          <FilterBadge active={outcomeFilter === outcome} tone={REQUIREMENT_ACTION_OUTCOME_TONE[outcome]} onClick={() => toggleOutcomeFilter(outcome)}>
            {actionResultsText(a.result_summary)}
          </FilterBadge>
        );
      },
    },
    {
      key: "assignee", label: strings.actions.assignee, sortable: true, optional: true,
      render: (a) => <span className="text-muted"><PrincipalBadge principal={a.assignee} placeholder={strings.reviews.unassigned} /></span>,
    },
    {
      key: "due_date", label: strings.actions.dueDate, sortable: true, optional: true,
      render: (a) => <span className="text-muted">{a.due_date ?? "—"}</span>,
    },
  ];
  const shown = useOptionalColumns("actions", columns, {
    empty: usePageListEmpty(actions),
    records: { projectId, artefactType: "requirement_action", rows: actions, rowId: (a) => a.id },
  });

  return (
    <div className="stack">
      <ListPageLayout
        title={strings.actions.title}
        actions={mayCreate && (
          <button className="btn btn-primary" onClick={() => setShowNewForm((v) => !v)}>
            <Plus /> {strings.actions.newAction}
          </button>
        )}
        columnChooser={shown.chooser}
        records={{ projectId: projectId ?? "", recordType: "requirement_action", filters: exportParams().toString(), onImported: reload }}
        filter={
          <FilterPanel sectionKey="projectActionsFilters">
            <FilterSelect
              label={strings.actions.actionType}
              value={typeFilter}
              onChange={setTypeFilter}
              allLabel={strings.actions.allTypes}
              options={actionTypes.map((at) => ({ value: at.id, label: at.name }))}
            />
            <FilterSelect
              label={strings.actions.outcome}
              value={outcomeFilter}
              onChange={setOutcomeFilter}
              allLabel={strings.actions.allOutcomes}
              options={OUTCOME_OPTIONS.map((o) => ({ value: o, label: REQUIREMENT_ACTION_OUTCOME_LABEL[o] }))}
            />
            <ProjectScopeFilter scope={projectScope} />
            {projectId && <TagFilterField projectId={projectId} artefactType="requirement_action" filter={tagFilter} />}
            <SortField list={listSort} columns={columns} codeKey="unique_code" />
            <FilterCheckbox label={strings.actions.includeArchived} checked={includeArchived} onChange={setIncludeArchived} />
          </FilterPanel>
        }
      >
        {showNewForm && projectId && (
          <ActionFormModal
            projectId={projectId} actionTypes={actionTypes} orgUsers={orgUsers} organizationId={organizationId}
            error={createError} onCancel={() => { setShowNewForm(false); setCreateError(null); }}
            onSave={createAction}
          />
        )}
          <div className="stack">
            {!actions && <Spinner />}
            {actions && actions.length === 0 && <p className="text-muted">{strings.actions.empty}</p>}
            {actions && actions.length > 0 && (
              <RecordList
                view={viewMode} tile={{ name: (a) => a.title, extra: (a) => <ProjectScopeLabel row={a} /> }}
                ariaLabel={strings.actions.title}
                columns={shown.columns}
                rows={sortRows(actions, listSort.sort, sortValues)}
                rowKey={(a) => a.id}
                sort={listSort.sort}
                onSort={listSort.onHeaderSort}
                rowAccent={ENTITY_ACCENT_COLOR.action}
                placements={{ projectId, artefactType: "requirement_action", rowId: (a) => a.id }}
                emptyState={null}
              />
            )}
          </div>
      </ListPageLayout>
    </div>
  );
}
