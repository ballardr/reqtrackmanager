/**
 * Module: modules/traceability/ProfileExemptionList
 *
 * The projects exempt from an Enforced profile, as a list narrowed by a search over the project name and the reason.
 *
 * Responsibilities: own the search, draw the sortable table with its Remove exemption row action, capped at a screenful
 * with Show all, and say when no project is exempt or none matches.
 *
 * Design decisions: the search and sort live in the address. The caller holds the sort and confirms a removal.
 *
 * Dependencies: `FilteredList`, `DirectoryTable`, `CappedList`, `ActionMenu`.
 */
import { ActionMenu } from "../../components/ActionMenu";
import { CappedList } from "../../components/CappedList";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilteredList } from "../../components/FilteredList";
import type { SortState } from "../../components/sortState";
import { useUrlText } from "../../hooks/useUrlFilter";
import { sortRows, type SortValue } from "../../utils/sortRows";
import type { ProfileExemption } from "./types";

export const EXEMPTION_SORT_KEYS = ["exempt_project", "exempt_children", "exempt_reason"] as const;

const SORT_VALUES: Record<string, (row: ProfileExemption) => SortValue> = {
  exempt_project: (row) => row.project_name,
  exempt_children: (row) => (row.include_children ? "Yes" : "No"),
  exempt_reason: (row) => row.reason,
};

/**
 * @param exemptions Every exemption of the profile.
 * @param sort The page's sort, or `null` for the server's order (project name).
 * @param onSort Called with the column key of a header click.
 * @param onRemove Called with the exemption whose removal was asked for.
 * @returns The list with its search, or a note that no project is exempt.
 */
export function ProfileExemptionList({
  exemptions, sort, onSort, onRemove,
}: {
  exemptions: ProfileExemption[];
  sort: SortState<string> | null;
  onSort: (key: string) => void;
  onRemove: (exemption: ProfileExemption) => void;
}) {
  const [search, setSearch] = useUrlText("exempt_search");

  if (exemptions.length === 0) return <p className="text-muted">No project is exempt from this profile.</p>;

  const wanted = search.trim().toLocaleLowerCase();
  const matching = exemptions.filter((row) =>
    wanted === "" || row.project_name.toLocaleLowerCase().includes(wanted) || row.reason.toLocaleLowerCase().includes(wanted),
  );
  const columns: DirectoryColumn<ProfileExemption>[] = [
    { key: "exempt_project", label: "Project", sortable: true, minWidth: "12rem", render: (row) => <CellText lines={2}>{row.project_name}</CellText> },
    { key: "exempt_children", label: "Includes nested projects", sortable: true, render: (row) => (row.include_children ? "Yes" : "No") },
    { key: "exempt_reason", label: "Reason", sortable: true, render: (row) => <CellText lines={2}>{row.reason || "None recorded"}</CellText> },
    {
      key: "actions", label: <span className="sr-only">Actions</span>, width: "3rem",
      render: (row) => (
        <ActionMenu triggerLabel={`Actions for the exemption of ${row.project_name}`} items={[{ label: "Remove exemption", danger: true, onSelect: () => onRemove(row) }]} />
      ),
    },
  ];

  return (
    <FilteredList
      sectionKey="traceability.profileExemptions" total={exemptions.length} matching={matching.length}
      search={search} onSearchChange={setSearch} searchPlaceholder="Search by project or reason"
    >
      {matching.length === 0 ? (
        <p className="text-muted">No exemption matches the search.</p>
      ) : (
        <CappedList
          items={sortRows(matching, sort, SORT_VALUES)} noun="exemptions" modalTitle="Exemptions"
          renderList={(items) => (
            <DirectoryTable
              ariaLabel="Exempt projects" columns={columns} rows={items} rowKey={(row) => row.project_id}
              sort={sort} onSort={onSort} emptyState={null}
            />
          )}
        />
      )}
    </FilteredList>
  );
}
