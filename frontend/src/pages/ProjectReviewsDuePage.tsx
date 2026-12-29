import { useEffect, useState } from "react";

import { useUrlFlag, useUrlText } from "../hooks/useUrlFilter";
import { RecordCode } from "../components/RecordCode";
import { Link, useParams } from "react-router-dom";

import { api } from "../api/client";
import type { Component, RequirementDueForReview } from "../api/types";
import { principalText } from "../api/types";
import { CellText } from "../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../components/DirectoryTable";
import { FilterCheckbox, FilterPanel } from "../components/FilterPanel";
import { FilterSelect } from "../components/FilterSelect";
import { ListPageLayout } from "../components/ListPageLayout";
import { LoadFailed } from "../components/LoadFailed";
import { PrincipalBadge } from "../components/PrincipalBadge";
import { SortField } from "../components/SortField";
import { Spinner } from "../components/Spinner";
import { useStrings } from "../context/TerminologyContext";
import { useOptionalColumns } from "../hooks/useOptionalColumns";
import { usePageListEmpty } from "../hooks/usePageListEmpty";
import { useListSort } from "../hooks/useListSort";
import { sortRows, type SortValue } from "../utils/sortRows";

/** What each sortable column orders by; a requirement with no reviewer sorts last. */
const SORT_VALUES: Record<string, (item: RequirementDueForReview) => SortValue> = {
  unique_code: (item) => item.unique_code,
  name: (item) => item.name,
  component: (item) => item.component_name,
  review_date: (item) => item.review_date,
  reviewer: (item) => (item.reviewer ? principalText(item.reviewer) : null),
};

/** Requirements due or overdue for review, project-basis (C-R-09), with a
 * filter panel (component/reviewer) for projects with enough due reviews
 * that a flat list stops being scannable. */
export function ProjectReviewsDuePage() {
  const strings = useStrings();
  const { projectId } = useParams<{ projectId: string }>();
  const [items, setItems] = useState<RequirementDueForReview[] | null>(null);
  const [components, setComponents] = useState<Component[]>([]);
  // A refused read shows the failure with Retry (`attempt` makes the same filters load again).
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  // Filters live in the URL so the list comes back as it was left after a visit to a requirement.
  const [componentId, setComponentId] = useUrlText("component");
  // "<type>:<id>" of the chosen reviewer (a user or a group), or "".
  const [reviewerKey, setReviewerKey] = useUrlText("reviewer");
  const [mineOnly, setMineOnly] = useUrlFlag("mine");
  // The endpoint returns every due review, so the browser orders them; the earliest review date is first.
  const listSort = useListSort("project_reviews_due", Object.keys(SORT_VALUES), "review_date");

  useEffect(() => {
    if (!projectId) return;
    api.get<Component[]>(`/api/v1/projects/${projectId}/components`).then(setComponents);
  }, [projectId]);

  useEffect(() => {
    if (!projectId) return;
    const params = new URLSearchParams();
    if (componentId) params.set("component_id", componentId);
    if (reviewerKey) {
      const [type, id] = reviewerKey.split(":");
      params.set("reviewer_type", type);
      params.set("reviewer_id", id);
    }
    if (mineOnly) params.set("reviewer_mine", "true");
    api
      .get<RequirementDueForReview[]>(`/api/v1/projects/${projectId}/requirements/reviews/due?${params.toString()}`)
      .then(
        (rows) => {
          setFailed(false);
          setItems(rows);
        },
        () => setFailed(true),
      );
  }, [projectId, componentId, reviewerKey, mineOnly, attempt]);

  const reviewers = Array.from(
    new Map(
      (items ?? []).flatMap((i) => (i.reviewer ? [[`${i.reviewer.type}:${i.reviewer.id}`, principalText(i.reviewer)] as const] : []))
    ).entries()
  );

  const columns: DirectoryColumn<RequirementDueForReview>[] = [
    { key: "unique_code", label: strings.actions.uniqueCode, sortable: true, render: (item) => <RecordCode code={item.unique_code} /> },
    {
      key: "name", label: strings.requirements.name, sortable: true,
      render: (item) => <Link to={`/projects/${item.project_id}/requirements/${item.requirement_id}`}><CellText lines={2}>{item.name}</CellText></Link>,
    },
    { key: "component", label: strings.admin.components, sortable: true, optional: true, render: (item) => <CellText lines={2}>{item.component_name}</CellText> },
    { key: "review_date", label: strings.reviews.reviewDate, sortable: true, render: (item) => item.review_date },
    {
      key: "reviewer", label: strings.reviews.reviewer, sortable: true, optional: true,
      render: (item) => <PrincipalBadge principal={item.reviewer} placeholder={strings.reviews.unassigned} />,
    },
  ];
  const shown = useOptionalColumns("project_reviews_due", columns, { empty: usePageListEmpty(items) });

  if (failed) {
    return (
      <LoadFailed
        message={strings.requestFailure.loadFailed(strings.requestFailure.reviewsDue)}
        onRetry={() => {
          setFailed(false);
          setAttempt((n) => n + 1);
        }}
      />
    );
  }
  if (!items) return <Spinner />;

  return (
    <div className="stack">
      <ListPageLayout
        title={strings.reviews.projectTitle}
        columnChooser={shown.chooser}
        filter={
          <FilterPanel sectionKey="projectReviewsDueFilters">
            <FilterSelect
              label={strings.requirements.component}
              value={componentId}
              onChange={setComponentId}
              allLabel={strings.reviews.allComponents}
              options={components.map((c) => ({ value: c.id, label: c.name }))}
            />
            <FilterSelect
              label={strings.filters.reviewer}
              value={reviewerKey}
              onChange={setReviewerKey}
              allLabel={strings.reviews.allReviewers}
              options={reviewers.map(([key, name]) => ({ value: key, label: name }))}
            />
            <FilterCheckbox label={strings.reviews.assignedToMe} checked={mineOnly} onChange={setMineOnly} />
            <SortField
              list={listSort} columns={columns} codeKey="" titleKey="name" timeChoices={false}
              describe={{ unique_code: strings.sort.code.replace("{label}", strings.actions.uniqueCode) }}
            />
          </FilterPanel>
        }
      >
        <div className="stack">
          <DirectoryTable
            ariaLabel={strings.reviews.projectTitle} columns={shown.columns} rows={sortRows(items, listSort.sort, SORT_VALUES)}
            rowKey={(item) => item.requirement_id} sort={listSort.sort} onSort={listSort.onHeaderSort}
            emptyState={<p className="text-muted">{strings.reviews.empty}</p>}
          />
        </div>
      </ListPageLayout>
    </div>
  );
}
