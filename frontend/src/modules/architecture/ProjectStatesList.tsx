/**
 * Module: modules/architecture/ProjectStatesList
 *
 * The States tab of `SystemArchitecturePage` (`?tab=states`; `chrome` is the page's tab strip): one flat list of the states
 * (and markers) of every state machine diagram in the project. The columns read from the whole to the part: the state's code,
 * its state machine diagram (a link to it), the element, then the state's name and kind. A state is a registered record
 * type, so the list filters (search, kind, tags, project scope), sorts on a header click (the sort in the URL), exports from the
 * shared list actions and keeps its place like every record list; its code opens the state machine diagram with the state
 * selected. A state is created and edited inside its diagram's editor, so the tab has no New button and no import (a state is
 * meaningful only with its transitions).
 */
import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { rowProjectId } from "../../api/projectScope";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilterPanel } from "../../components/FilterPanel";
import { FilterSelect } from "../../components/FilterSelect";
import { ListPageLayout } from "../../components/ListPageLayout";
import { ProjectScopeFilter } from "../../components/ProjectScopeFilter";
import { ProjectScopeLabel } from "../../components/ProjectScopeLabel";
import { RecordCode } from "../../components/RecordCode";
import { Spinner } from "../../components/Spinner";
import { TagFilterField } from "../../components/TagFilterField";
import { toErrorMessage } from "../../context/ToastContext";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { usePageListEmpty } from "../../hooks/usePageListEmpty";
import { useProjectScope } from "../../hooks/useProjectScope";
import { useTagFilter } from "../../hooks/useTagFilter";
import { useUrlChoice, useUrlText } from "../../hooks/useUrlFilter";
import { addSortParams, useListSort } from "../../hooks/useListSort";
import { SortField } from "../../components/SortField";
import { labelOptions } from "../../utils/labelOptions";
import { addSharedListFilters } from "../../utils/listFilterParams";
import { sortRows } from "../../utils/sortRows";
import { STATE_SORT_KEYS, STATE_SORT_VALUES } from "./architectureSort";
import { ARCHITECTURE_PAGE_TITLE, diagramEditorPath, type ArchitectureListChrome } from "./architectureTabs";
import { projectStateApi } from "./api";
import { ARCHITECTURE_HELP } from "./help";
import { STATE_KIND_LABEL, type ArchitectureState, type StateKind } from "./types";

const KINDS = Object.keys(STATE_KIND_LABEL) as StateKind[];

/** @param chrome The page's tab strip and layout props. */
export function ProjectStatesList({ chrome }: { chrome?: ArchitectureListChrome }) {
  const { projectId = "" } = useParams<{ projectId: string }>();
  const [search, setSearch] = useUrlText("q");
  const [kindFilter, setKindFilter] = useUrlChoice("kind", KINDS);
  const listSort = useListSort("states", STATE_SORT_KEYS, "code");
  const tagFilter = useTagFilter();
  const projectScope = useProjectScope(projectId);
  const [states, setStates] = useState<ArchitectureState[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    if (!projectId) return;
    let active = true;
    projectStateApi(projectId).list({ ...tagFilter.listFilters, project_scope: projectScope.scope })
      .then((list) => { if (active) { setStates(list); setLoadError(null); } })
      .catch((err) => { if (active) setLoadError(toErrorMessage(err, "State machine diagrams are not enabled for this project, or you do not have access to them.")); });
    return () => { active = false; };
  }, [projectId, tagFilter.listFilters, projectScope.scope]);

  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return (states ?? []).filter((s) => (
      (!kindFilter || s.kind === kindFilter)
      && (!needle || `${s.unique_code} ${s.name} ${s.description} ${s.label} ${s.state_machine_diagram_code} ${s.state_machine_diagram_name}`.toLowerCase().includes(needle))
    ));
  }, [states, kindFilter, search]);
  const sorted = useMemo(() => sortRows(filtered, listSort.sort, STATE_SORT_VALUES), [filtered, listSort.sort]);

  const columns: DirectoryColumn<ArchitectureState>[] = [
    { key: "code", label: "Code", sortable: true, render: (s) => <RecordCode code={s.unique_code} ownerProjectCode={s.from_project_code} /> },
    {
      key: "diagram", label: "State machine diagram", sortable: true, optional: true,
      render: (s) => (
        <Link to={diagramEditorPath(rowProjectId(s, projectId), "state_machine", s.state_machine_diagram_id)}>
          {s.state_machine_diagram_code} {s.state_machine_diagram_name}
        </Link>
      ),
    },
    { key: "element", label: "Element", sortable: true, optional: true, render: (s) => `${s.element_code ?? ""} ${s.element_name ?? ""}`.trim() || "—" },
    { key: "name", label: "Name", sortable: true, render: (s) => <>{s.name}<ProjectScopeLabel row={s} /></> },
    { key: "kind", label: "Kind", sortable: true, optional: true, render: (s) => STATE_KIND_LABEL[s.kind] },
  ];

  const shown = useOptionalColumns("architecture_states", columns, { empty: usePageListEmpty(states), records: { projectId, artefactType: "architecture_state", rows: states, rowId: (s) => s.id } });

  if (!projectId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (states === null) return <Spinner />;

  function filterParams(): URLSearchParams {
    const params = new URLSearchParams();
    if (kindFilter) params.set("kind", kindFilter);
    if (search.trim()) params.set("search", search.trim());
    addSharedListFilters(params, tagFilter, projectScope);
    addSortParams(params, listSort.sort);
    return params;
  }

  return (
    <div className="stack">
      <ListPageLayout
        title={ARCHITECTURE_PAGE_TITLE} {...chrome}
        records={{ projectId, recordType: "architecture_state", filters: filterParams().toString(), kindLabel: "states" }}
        columnChooser={shown.chooser}
        filter={
          <FilterPanel
            sectionKey="architecture.states" total={filtered.length}
            search={search} onSearchChange={setSearch} searchPlaceholder="Search states…" searchAriaLabel="Search states"
          >
            <FilterSelect
              label="Kind" value={kindFilter} onChange={setKindFilter} allLabel="All kinds" help={ARCHITECTURE_HELP.stateKind}
              options={labelOptions(STATE_KIND_LABEL)}
            />
            <ProjectScopeFilter scope={projectScope} />
            <TagFilterField projectId={projectId} artefactType="architecture_state" filter={tagFilter} components={false} />
            <SortField list={listSort} columns={columns} />
          </FilterPanel>
        }
      >
        <DirectoryTable
          ariaLabel="States" columns={shown.columns} rows={sorted} rowKey={(s) => s.id}
          sort={listSort.sort} onSort={listSort.onHeaderSort}
          rowHref={(s) => `${diagramEditorPath(rowProjectId(s, projectId), "state_machine", s.state_machine_diagram_id)}?state=${s.id}`}
          emptyState={<p className="text-muted">{states.length === 0 ? "No states drawn for this project yet." : "No states match these filters."}</p>}
        />
      </ListPageLayout>
    </div>
  );
}
