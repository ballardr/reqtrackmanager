/**
 * Module: modules/context_strategy/ProjectOpenQuestionsPage
 *
 * The project-scoped Open Question list route, mounted at
 * `/projects/:projectId/modules/context_strategy/open-questions` (the module's last top-level nav-rail entry). It has
 * `ProjectPainPointsPage.tsx`'s `DirectoryTable`, `FilterPanel` and "New X" `Modal` shape. Open Question is
 * project-scoped only, so there is no organisation-scoped sibling panel and no type vocabulary to load.
 *
 * The list column shows `question`, which is the display title (see `types.ts`).
 *
 * The list opens on unresolved Open Questions only (the "Open only" filter is ticked and visible); a link with a valid
 * `status`, or `open=0`, starts with it off (`hooks/useOpenOnly.ts`).
 *
 * Filters can be pre-set from the URL (a report figure links here, e.g. `?open=1&overdue=1`): `status`, `priority`,
 * `open=1|0` (unresolved; the default), `overdue=1` (due date passed) and `unowned=1`. They only seed the state; each
 * is a visible control in the filter panel.
 */
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import type { Project } from "../../api/types";
import { api } from "../../api/client";
import type { DirectoryColumn } from "../../components/DirectoryTable";
import { markdownPlainText } from "../../utils/markdownPlain";
import { RecordList } from "../../components/RecordList";
import { useViewMode } from "../../components/ViewToggle";
import { FilterCheckbox, FilterPanel } from "../../components/FilterPanel";
import { FilterSelect } from "../../components/FilterSelect";
import { useNavGroupTabs } from "../../hooks/useNavGroupTabs";
import { ListPageLayout } from "../../components/ListPageLayout";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import { useInitialSearchParams } from "../../hooks/useInitialSearchParams";
import { useOpenOnly } from "../../hooks/useOpenOnly";
import { OPEN_QUESTION_SORT_KEYS, OPEN_QUESTION_SORT_VALUES } from "./contextStrategySort";
import { projectOpenQuestionApi } from "./api";
import { OpenQuestionFormModal } from "./OpenQuestionFormModal";
import { OPEN_QUESTION_OPEN_STATUSES, OPEN_QUESTION_PRIORITY_LABEL, OPEN_QUESTION_STATUS_LABEL, OPEN_QUESTION_STATUS_TONE } from "./types";
import type { OpenQuestion, OpenQuestionFieldValues, OpenQuestionPriority, OpenQuestionStatus } from "./types";
import { Badge } from "../../components/Badge";
import { MarkdownSummary } from "../../components/MarkdownSummary";
import { RecordCode } from "../../components/RecordCode";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useMayCreateRecord } from "../../hooks/useMayCreateRecord";
import { useUrlChoice, useUrlFlag, useUrlText } from "../../hooks/useUrlFilter";
import { addSortParams, useListSort } from "../../hooks/useListSort";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { usePageListEmpty } from "../../hooks/usePageListEmpty";
import { SortField } from "../../components/SortField";
import { sortRows } from "../../utils/sortRows";
import { rowProjectId } from "../../api/projectScope";
import { ProjectScopeFilter } from "../../components/ProjectScopeFilter";
import { ProjectScopeLabel } from "../../components/ProjectScopeLabel";
import { useProjectScope } from "../../hooks/useProjectScope";
import { localToday } from "../../utils/localDate";
import { useTagFilter } from "../../hooks/useTagFilter";
import { TagFilterField } from "../../components/TagFilterField";
import { useCommitQuickLinks } from "../../hooks/useCommitQuickLinks";
import { useCommitTags } from "../../hooks/useCommitTags";
import { useCreatedToast } from "../../hooks/useCreatedToast";
import { addSharedListFilters } from "../../utils/listFilterParams";
import { useStrings } from "../../context/TerminologyContext";
import { labelOptions } from "../../utils/labelOptions";
import { LEGACY_STATUS_PARAMS } from "../../utils/legacyStatus";
import { showsEnded } from "../../utils/endedFilter";

export function ProjectOpenQuestionsPage() {
  const strings = useStrings();
  const { projectId } = useParams<{ projectId: string }>();
  const groupTabs = useNavGroupTabs(projectId ?? "");
  const navigate = useNavigate();
  const commitQuickLinks = useCommitQuickLinks(projectId ?? "", "open_question");
  const commitTags = useCommitTags(projectId ?? "", "open_question");
  const announceCreated = useCreatedToast(projectId ?? "", "open_question");
  const initial = useInitialSearchParams();
  const [project, setProject] = useState<Project | null>(null);
  const [openQuestions, setOpenQuestions] = useState<OpenQuestion[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Filters live in the URL so the list comes back as it was left after a visit to a record.
  const [search, setSearch] = useUrlText("q");
  const [statusFilter, setStatusFilter] = useUrlChoice("status", Object.keys(OPEN_QUESTION_STATUS_LABEL) as OpenQuestionStatus[], LEGACY_STATUS_PARAMS);
  const [priorityFilter, setPriorityFilter] = useUrlChoice("priority", Object.keys(OPEN_QUESTION_PRIORITY_LABEL) as OpenQuestionPriority[]);
  const [includeArchived, setIncludeArchived] = useUrlFlag("archived");
  const listEnded = showsEnded(includeArchived, statusFilter);
  const listSort = useListSort("open_questions", OPEN_QUESTION_SORT_KEYS, "code");
  const viewMode = useViewMode("context_strategy.open_questions", "list");
  const tagFilter = useTagFilter();
  const projectScope = useProjectScope(projectId);
  const [openOnly, setOpenOnly] = useOpenOnly(initial, Object.keys(OPEN_QUESTION_STATUS_LABEL));
  const [overdueOnly, setOverdueOnly] = useUrlFlag("overdue");
  const [unownedOnly, setUnownedOnly] = useUrlFlag("unowned");

  const [creating, setCreating] = useState(false);
  const mayCreate = useMayCreateRecord({ projectId }, "open_question");
  const [createError, setCreateError] = useState<string | null>(null);

  async function reloadOpenQuestions() {
    if (!projectId) return;
    try {
      setOpenQuestions(await projectOpenQuestionApi.list(projectId, { include_archived: listEnded, ...tagFilter.listFilters, project_scope: projectScope.scope }));
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, "The Context & Strategy module is not enabled for this project's organisation, or you do not have access to it."));
    }
  }

  useEffect(() => {
    if (!projectId) return;
    api.get<Project>(`/api/v1/projects/${projectId}`).then(setProject);
  }, [projectId]);

  useLoadOnChange(reloadOpenQuestions, [projectId, listEnded, tagFilter.query, projectScope.scope]);

  /** The list's filters by the names its export takes; the server applies the same rules the page does. */
  function filterParams(): URLSearchParams {
    const params = new URLSearchParams();
    if (statusFilter) params.set("status", statusFilter);
    if (priorityFilter) params.set("priority", priorityFilter);
    if (search) params.set("search", search);
    if (includeArchived) params.set("include_archived", "true");
    if (openOnly) params.set("open_only", "true");
    if (overdueOnly) params.set("overdue_only", "true");
    if (unownedOnly) params.set("unowned_only", "true");
    addSharedListFilters(params, tagFilter, projectScope);
    addSortParams(params, listSort.sort);
    return params;
  }

  const columns: DirectoryColumn<OpenQuestion>[] = [
    { key: "question", label: "Question", sortable: true, render: (q) => <><MarkdownSummary text={q.question} math /><ProjectScopeLabel row={q} /></> },
    { key: "code", label: "Code", sortable: true, render: (q) => <RecordCode code={q.unique_code} ownerProjectCode={q.from_project_code} /> },
    { key: "priority", label: "Priority", sortable: true, optional: true, render: (q) => OPEN_QUESTION_PRIORITY_LABEL[q.priority] },
    {
      key: "status", label: "Status", sortable: true,
      render: (q) => <Badge tone={OPEN_QUESTION_STATUS_TONE[q.status]}>{OPEN_QUESTION_STATUS_LABEL[q.status]}</Badge>,
    },
    { key: "due_date", label: "Due", sortable: true, optional: true, render: (q) => q.due_date ?? "—" },
  ];

  const shown = useOptionalColumns("context_open_questions", columns, { empty: usePageListEmpty(openQuestions), records: { projectId, artefactType: "open_question", rows: openQuestions, rowId: (q) => q.id } });

  if (!projectId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (openQuestions === null || project === null) return <Spinner />;

  const today = localToday(); // the person's own day, as the export's filter reads it
  const matches = (q: OpenQuestion, applyOpenOnly: boolean) => {
    if (applyOpenOnly && !OPEN_QUESTION_OPEN_STATUSES.includes(q.status)) return false;
    if (overdueOnly && !(q.due_date !== null && q.due_date < today)) return false;
    if (unownedOnly && q.owner !== null) return false;
    if (statusFilter && q.status !== statusFilter) return false;
    if (priorityFilter && q.priority !== priorityFilter) return false;
    if (search && !`${q.unique_code} ${q.question}`.toLowerCase().includes(search.toLowerCase())) return false;
    return true;
  };
  const filtered = openQuestions.filter((q) => matches(q, openOnly));
  // An empty list the "Open only" default caused says so, so it is not read as "nothing recorded".
  const emptyBecauseOfOpenOnly = openOnly && filtered.length === 0 && openQuestions.some((q) => matches(q, false));

  return (
    <div className="stack">
      <ListPageLayout
        title="Open questions"
        columnChooser={shown.chooser}
        tabs={groupTabs.tabs}
        contentProps={groupTabs.contentProps}
        records={{ projectId, recordType: "open_question", filters: filterParams().toString(), onImported: reloadOpenQuestions }}
        actions={mayCreate && (
          <button className="btn btn-primary" style={{ alignSelf: "flex-start" }} onClick={() => setCreating(true)}>
            New Open Question
          </button>
        )}
        filter={
          <FilterPanel
            sectionKey="context_strategy.open_questions.list" total={filtered.length}
            search={search} onSearchChange={setSearch} searchPlaceholder="Search Open Questions…" searchAriaLabel="Search Open Questions"
          >
            <FilterSelect
              label={strings.filters.status}
              value={statusFilter}
              onChange={setStatusFilter}
              allLabel="All statuses"
              options={labelOptions(OPEN_QUESTION_STATUS_LABEL)}
            />
            <FilterSelect
              label={strings.filters.priority}
              value={priorityFilter}
              onChange={setPriorityFilter}
              allLabel="All priorities"
              options={labelOptions(OPEN_QUESTION_PRIORITY_LABEL)}
            />
            <FilterCheckbox label="Open only" checked={openOnly} onChange={setOpenOnly} />
            <FilterCheckbox label="Overdue only" checked={overdueOnly} onChange={setOverdueOnly} />
            <FilterCheckbox label="Unowned only" checked={unownedOnly} onChange={setUnownedOnly} />
            <ProjectScopeFilter scope={projectScope} />
            {projectId && <TagFilterField projectId={projectId} artefactType="open_question" filter={tagFilter} />}
            <SortField list={listSort} columns={columns} codeKey="code" titleKey="question" />
            <FilterCheckbox label="Show ended" checked={includeArchived} onChange={setIncludeArchived} />
          </FilterPanel>
        }
      >
        <RecordList
          view={viewMode} tile={{ name: (q) => markdownPlainText(q.question, { math: true }), extra: (q) => <ProjectScopeLabel row={q} /> }}
          ariaLabel="Open questions"
          columns={shown.columns}
          rows={sortRows(filtered, listSort.sort, OPEN_QUESTION_SORT_VALUES)}
          sort={listSort.sort}
          onSort={listSort.onHeaderSort}
          rowKey={(q) => q.id}
          placements={{ projectId, artefactType: "open_question", rowId: (q) => q.id }}
          onRowClick={(q) => navigate(`/projects/${rowProjectId(q, projectId)}/modules/context_strategy/open-questions/${q.id}`)}
          emptyState={
            <p className="text-muted">
              {emptyBecauseOfOpenOnly
                ? "No open Open Questions. Untick Open only to include completed and abandoned ones."
                : openQuestions.length > 0
                  ? "No Open Questions match these filters."
                  : "No Open Questions recorded for this project yet."}
            </p>
          }
        />
      </ListPageLayout>

      {creating && (
        <OpenQuestionFormModal
          projectId={projectId}
          error={createError}
          onCancel={() => { setCreating(false); setCreateError(null); }}
          onSave={async (values: OpenQuestionFieldValues, quickLinks, tags) => {
            setCreateError(null);
            try {
              const created = await projectOpenQuestionApi.create(projectId, values);
              announceCreated("Open Question", created);
              setCreating(false);
              await commitQuickLinks(created.id, quickLinks);
              await commitTags(created.id, tags);
              await reloadOpenQuestions();
            } catch (err) {
              setCreateError(toErrorMessage(err, "Could not create Open Question."));
            }
          }}
        />
      )}
    </div>
  );
}
