/**
 * Module: components/ProjectGroupsTable
 *
 * The Groups table of project administration: each project group, and each member source (another project the project
 * consumes members from), as one type-badged list.
 *
 * Responsibilities: the columns (Name, Type, Role, Source, Members and a member source's Remove action) and their column
 * chooser; the role picker of a group; the order of the rows.
 *
 * Design decisions:
 * - `groups` arrives sorted and paginated by the server; member sources are a fixed, fully loaded set ordered here by
 *   the text each cell shows. They lead the groups, so "Load more" only appends groups, except under a descending Type
 *   sort (they follow) and the Source sort (they stand where "Direct" falls).
 * - A required group's roles are read as text, since what requires it sets them; its Source says so
 *   (`GroupAccessSource`).
 * - A member source's row is read-only detail with no panel to open.
 *
 * Dependencies: `DirectoryTable`, `FilteredList`, `useOptionalColumns`, `MultiSelectDropdown`, `AccessSource`, `ManagedGroupNotice`.
 */
import type { ComponentProps, ReactNode } from "react";

import { PROJECT_ROLE_INHERITANCE_MODE_LABEL, PROJECT_ROLE_LABEL, PROJECT_ROLE_ORDER } from "../api/types";
import type { ProjectGroup, ProjectMemberSource, ProjectRole } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { useOptionalColumns } from "../hooks/useOptionalColumns";
import { useUnfilteredTotal } from "../hooks/useUnfilteredTotal";
import { accessSourceLabel, groupAccessOrigin } from "../utils/accessSource";
import { sortRows } from "../utils/sortRows";
import { GroupAccessSource } from "./AccessSource";
import { Badge } from "./Badge";
import { CellText } from "./CellText";
import { DirectoryTable, type DirectoryColumn } from "./DirectoryTable";
import { FilteredList } from "./FilteredList";
import { ManagedGroupNotice } from "./ManagedGroupNotice";
import { MultiSelectDropdown } from "./MultiSelectDropdown";
import type { SortState } from "./sortState";

/** The table's sortable columns. */
export type ProjectGroupSortKey = "name" | "type" | "role" | "source" | "members";

type Row = { kind: "group"; group: ProjectGroup } | { kind: "member_source"; source: ProjectMemberSource };

/**
 * @param filtered The search (`FilteredList` props other than the list and its controls).
 * @param narrowed Whether a search is in use, so the unfiltered count can be kept for the result count.
 * @param addButton The New group button, placed with the other controls.
 * @param groups The loaded project groups, in the server's order for `sort`.
 * @param memberSources Every member source of the project.
 * @param total The number of rows there are, loaded or not.
 * @param sort / onSort The active sort and a header click.
 * @param onLoadMore Loads the next page of groups.
 * @param onOpenGroup Opens a group's panel.
 * @param onToggleRole Grants (`true`) or revokes one project role of a group.
 * @param managerSourceCount How many sources give the project a manager; the last one's manager role cannot be cleared.
 * @param onRemoveMemberSource Removes a member source.
 */
export function ProjectGroupsTable({
  filtered, narrowed, addButton, groups, memberSources, total, sort, onSort, onLoadMore, onOpenGroup, onToggleRole, managerSourceCount, onRemoveMemberSource,
}: {
  filtered: Omit<ComponentProps<typeof FilteredList>, "children" | "toolbar" | "total" | "matching">;
  narrowed: boolean;
  addButton: ReactNode;
  groups: ProjectGroup[];
  memberSources: ProjectMemberSource[];
  total: number;
  sort: SortState<ProjectGroupSortKey> | null;
  onSort: (key: ProjectGroupSortKey) => void;
  onLoadMore: () => void;
  onOpenGroup: (groupId: string) => void;
  onToggleRole: (groupId: string, role: ProjectRole, checked: boolean) => void;
  managerSourceCount: number;
  onRemoveMemberSource: (sourceProjectId: string) => void;
}) {
  const strings = useStrings();
  const memberSourceLabel = (source: ProjectMemberSource) =>
    source.mirror_mode === "mirror_role" && source.mirror_filter_role
      ? strings.admin.memberSourceModeRole(PROJECT_ROLE_LABEL[source.mirror_filter_role])
      : PROJECT_ROLE_INHERITANCE_MODE_LABEL[source.mirror_mode];
  const direct = strings.membersTable.sourceDirectRole;

  const sourceRows = sortRows(memberSources.map((source): Row => ({ kind: "member_source", source })), sort, {
    name: (row) => (row.kind === "member_source" ? row.source.source_project_name : null),
    type: (row) => (row.kind === "member_source" ? strings.admin.groupTypeBadgeMemberSource : null),
    role: (row) => (row.kind === "member_source" ? memberSourceLabel(row.source) : null),
    source: () => direct,
    members: () => null,
  });
  const groupRows = groups.map((group): Row => ({ kind: "group", group }));
  /** The number of group rows ahead of the member-source rows. */
  function groupsAhead(): number {
    if (sort?.key === "type") return sort.direction === "desc" ? groups.length : 0;
    if (sort?.key !== "source") return 0;
    const at = groups.findIndex((group) => {
      const order = accessSourceLabel(strings, groupAccessOrigin(group)).localeCompare(direct);
      return sort.direction === "asc" ? order >= 0 : order <= 0;
    });
    return at === -1 ? groups.length : at;
  }
  const ahead = groupsAhead();
  const rows = [...groupRows.slice(0, ahead), ...sourceRows, ...groupRows.slice(ahead)];

  /** A group's roles: read as text for a required group, the role picker otherwise. */
  function groupRoles(group: ProjectGroup) {
    if ((group.required_by?.length ?? 0) > 0) {
      return <CellText lines={2}>{group.roles.map((role) => PROJECT_ROLE_LABEL[role]).join(", ") || strings.admin.noRolesAssigned}</CellText>;
    }
    return (
      <MultiSelectDropdown
        triggerLabel={strings.admin.groupRolesFor(group.name)}
        emptyLabel={strings.admin.noRolesAssigned}
        options={PROJECT_ROLE_ORDER.map((role) => {
          const checked = group.roles.includes(role);
          const isLastManager = checked && role === "project_manager" && managerSourceCount <= 1;
          return {
            value: role,
            label: PROJECT_ROLE_LABEL[role],
            checked,
            disabled: isLastManager,
            title: isLastManager ? strings.membersTable.cannotRemoveLastManager : undefined,
            optionLabel: checked
              ? strings.membersTable.revokeRole(PROJECT_ROLE_LABEL[role], group.name)
              : strings.membersTable.grantRole(PROJECT_ROLE_LABEL[role], group.name),
            onToggle: () => onToggleRole(group.id, role, !checked),
          };
        })}
      />
    );
  }

  const columns: DirectoryColumn<Row>[] = [
    {
      key: "name", label: strings.admin.name, sortable: true, minWidth: "12rem",
      render: (row) => <CellText lines={2}>{row.kind === "group" ? row.group.name : row.source.source_project_name}</CellText>,
    },
    {
      key: "type", label: strings.admin.groupTypeColumn, sortable: true, optional: true,
      render: (row) => <Badge>{row.kind === "group" ? strings.admin.groupTypeBadgeGroup : strings.admin.groupTypeBadgeMemberSource}</Badge>,
    },
    {
      key: "role", label: strings.admin.groupRole, sortable: true, optional: true,
      render: (row) => {
        if (row.kind === "member_source") return <Badge>{memberSourceLabel(row.source)}</Badge>;
        if (row.group.manager_count === 0) return groupRoles(row.group);
        // A group with managers carries a warning beside its roles: whoever a manager adds receives them.
        return (
          <div className="stack" style={{ gap: "var(--space-1)", alignItems: "flex-start", minWidth: 0 }}>
            {groupRoles(row.group)}
            <ManagedGroupNotice compact count={row.group.manager_count} />
          </div>
        );
      },
    },
    {
      key: "source", label: strings.membersTable.source, sortable: true, optional: true,
      render: (row) =>
        row.kind === "group" ? <GroupAccessSource name={row.group.name} group={row.group} /> : <span className="text-muted">{direct}</span>,
    },
    {
      key: "members", label: strings.admin.groupMembersColumn, sortable: true, optional: true,
      render: (row) =>
        row.kind === "group" ? strings.admin.memberCount(row.group.member_user_ids.length) : <span className="text-muted">—</span>,
    },
    {
      key: "actions", label: "",
      render: (row) =>
        row.kind === "member_source" ? (
          <button type="button" className="btn" onClick={() => onRemoveMemberSource(row.source.source_project_id)}>
            {strings.admin.removeMemberSource}
          </button>
        ) : null,
    },
  ];
  const shown = useOptionalColumns("project_groups", columns, { empty: rows.length === 0 && !narrowed });

  const unfilteredTotal = useUnfilteredTotal(total, narrowed);

  return (
    <FilteredList {...filtered} total={unfilteredTotal} matching={total} toolbar={<>{shown.chooser}{addButton}</>}>
      <DirectoryTable
        ariaLabel={strings.admin.groups}
        columns={shown.columns}
        rows={rows}
        rowKey={(row) => (row.kind === "group" ? `group-${row.group.id}` : `member_source-${row.source.source_project_id}`)}
        sort={sort}
        onSort={(key) => onSort(key as ProjectGroupSortKey)}
        total={total}
        onLoadMore={onLoadMore}
        onRowClick={(row) => {
          if (row.kind === "group") onOpenGroup(row.group.id);
        }}
        rowNotOpenableReason={(row) => (row.kind === "member_source" ? strings.admin.memberSourceNotOpenable : undefined)}
        emptyState={<p className="text-muted">{strings.admin.noGroupsFound}</p>}
      />
    </FilteredList>
  );
}
