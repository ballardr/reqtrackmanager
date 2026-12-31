import { useState } from "react";
import { RecordCode } from "../components/RecordCode";
import { Link } from "react-router-dom";

import { api } from "../api/client";
import type { RequirementDueForReview } from "../api/types";
import { CellText } from "../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../components/DirectoryTable";
import { LoadFailed } from "../components/LoadFailed";
import { cycleSort, type SortState } from "../components/sortState";
import { Spinner } from "../components/Spinner";
import { useStrings } from "../context/TerminologyContext";
import { addSortParams } from "../hooks/useListSort";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { useRequestSequence } from "../hooks/useRequestSequence";
import { useUrlSort } from "../hooks/useUrlFilter";

const PAGE_SIZE = 30;

/** The columns the server orders the list by. */
const SORT_KEYS = ["code", "name", "project", "review_date"] as const;
type SortKey = (typeof SORT_KEYS)[number];

/** Due or overdue requirements assigned to the current user as reviewer, across every project they
 * have a role on (C-R-09, filtered per C-R-10); each row shows its project. */
export function MyReviewsDuePage() {
  const strings = useStrings();
  const [items, setItems] = useState<RequirementDueForReview[] | null>(null);
  const [total, setTotal] = useState(0);
  const [failed, setFailed] = useState(false);

  // The list is paged, so the server orders it; a slower answer to an earlier order never replaces a newer one.
  const [sort, setSort] = useUrlSort(SORT_KEYS);
  const beginLoad = useRequestSequence();

  async function load(offset: number, append: boolean) {
    const isLatest = beginLoad();
    const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
    if (sort) addSortParams(params, sort);
    const page = await api.getPage<RequirementDueForReview>(`/api/v1/me/reviews/due?${params.toString()}`);
    if (!isLatest()) return;
    setItems((prev) => (append && prev ? [...prev, ...page.items] : page.items));
    setTotal(page.total);
  }

  // The first page: a refused request shows the failure with Retry instead of leaving the spinner up.
  function loadFirstPage() {
    setFailed(false);
    load(0, false).catch(() => setFailed(true));
  }

  useLoadOnChange(loadFirstPage, [sort]);

  if (failed) return <LoadFailed message={strings.requestFailure.loadFailed(strings.requestFailure.reviewsDue)} onRetry={loadFirstPage} />;
  if (!items) return <Spinner />;

  const columns: DirectoryColumn<RequirementDueForReview>[] = [
    {
      key: "code", label: strings.actions.uniqueCode, sortable: true,
      render: (item) => <RecordCode code={item.unique_code} ownerProjectCode={item.project_code} />,
    },
    {
      key: "name", label: strings.requirements.name, sortable: true,
      render: (item) => <Link to={`/projects/${item.project_id}/requirements/${item.requirement_id}`}><CellText lines={2}>{item.name}</CellText></Link>,
    },
    {
      key: "project", label: strings.projects.title, sortable: true,
      render: (item) => <CellText lines={2} className="text-muted">{item.project_name ?? ""}</CellText>,
    },
    { key: "review_date", label: strings.reviews.reviewDate, sortable: true, render: (item) => item.review_date },
  ];

  return (
    <div className="stack">
      <h1 style={{ margin: 0 }}>{strings.reviews.myTitle}</h1>
      {/* filter-not-needed: a person's own due reviews, a short list that empties as they are recorded */}
      <DirectoryTable
        ariaLabel={strings.reviews.myTitle} columns={columns} rows={items} rowKey={(item) => item.requirement_id}
        sort={sort} onSort={(key) => setSort(cycleSort(sort, key as SortKey))}
        stackedSort={{
          onChange: (next) => setSort(next as SortState<SortKey> | null),
          defaultLabel: strings.reviews.defaultOrder, defaultHelp: strings.reviews.defaultOrderHelp,
        }}
        total={total} onLoadMore={() => load(items.length, true)}
        emptyState={<p className="text-muted">{strings.reviews.empty}</p>}
      />
    </div>
  );
}
