/**
 * Module: pages/ManagedGroupsPage
 *
 * "Groups I manage" (`/my-groups`): every organisation group and project group the signed-in person manages, in each
 * of their organisations, for someone who maintains a group's members without being an administrator.
 *
 * Responsibilities: list the groups (name, where the group applies, member and manager counts) with a search and
 * column sort kept in the address; open a group as its own page (`/my-groups/<kind>/<id>`) with the shared member editor
 * (`GroupMembersEditor`), the shared managers section (`GroupManagersSection`) and its history; reload after every
 * change, so a group the person stops managing leaves the list and its page reports that it is no longer available.
 *
 * Design decisions: the page reads `GET /orgs/{id}/managed-groups` for each of the person's organisations
 * (`api/groupManagers`), which carries each group's members resolved for display, so a manager who holds no role in a
 * project can still maintain a group of it. Another project's members in a project group are read-only here: only
 * whoever manages the project may change them. The list is not a record type, so it has no export or import.
 *
 * Dependencies: `api/groupManagers` (injectable), `ListPageLayout`, `DirectoryTable`, `FilterPanel`, `RecordHeader`.
 */
import { useState } from "react";
import { useParams } from "react-router-dom";

import { groupManagersApi, type GroupManagersApi, type GroupMemberRef, type GroupScope, type ManagedGroupsResult } from "../api/groupManagers";
import type { ManagedGroup } from "../api/types";
import { BackLink } from "../components/BackLink";
import { CellText } from "../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../components/DirectoryTable";
import { FilterPanel } from "../components/FilterPanel";
import { GroupHistorySection } from "../components/GroupHistorySection";
import { GroupManagersSection } from "../components/GroupManagersSection";
import { GroupMembersEditor } from "../components/GroupMembersEditor";
import { HeadedSection } from "../components/HeadedSection";
import { ItemRowList } from "../components/ItemRowList";
import { ListPageLayout } from "../components/ListPageLayout";
import { LoadFailed } from "../components/LoadFailed";
import { RecordHeader } from "../components/RecordHeader";
import { cycleSort } from "../components/sortState";
import { Spinner } from "../components/Spinner";
import { useOrgLabel } from "../context/BrandingContext";
import { useStrings } from "../context/TerminologyContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { useMutation } from "../hooks/useMutation";
import { usePrincipalDirectory } from "../hooks/usePrincipalDirectory";
import { useUrlSort, useUrlText } from "../hooks/useUrlFilter";
import { sortRows } from "../utils/sortRows";

type SortKey = "name" | "scope" | "members" | "managers";
const SORT_KEYS: readonly SortKey[] = ["name", "scope", "members", "managers"];
const ORG_GROUP_KINDS = ["org_group"] as const;

/** The address of a group's page: the kind tells an organisation group from a project group. */
function groupPath(group: ManagedGroup): string {
  return `/my-groups/${group.kind === "org_group" ? "org-group" : "project-group"}/${group.id}`;
}

/** The key of a list row: the kind tells an organisation group from a project group with the same id space. */
function groupKey(group: ManagedGroup): string {
  return `${group.kind}:${group.id}`;
}

/** The API address of a managed group. */
function scopeOf(group: ManagedGroup): GroupScope {
  return group.kind === "project_group" && group.project_id
    ? { kind: "project_group", organizationId: group.organization_id, projectId: group.project_id, groupId: group.id }
    : { kind: "org_group", organizationId: group.organization_id, groupId: group.id };
}

/**
 * Lists the groups the signed-in person manages and opens each one for editing.
 *
 * @param api The calls (the live ones by default).
 */
export function ManagedGroupsPage({ api = groupManagersApi }: { api?: GroupManagersApi }) {
  const strings = useStrings();
  const [result, setResult] = useState<ManagedGroupsResult | null>(null);
  const [failed, setFailed] = useState(false);
  const { kind: kindParam, groupId: groupIdParam } = useParams<{ kind?: string; groupId?: string }>();
  const [search, setSearch] = useUrlText("q");
  const [sort, setSort] = useUrlSort<SortKey>(SORT_KEYS);

  async function load() {
    try {
      setResult(await api.managedGroups());
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }
  useLoadOnChange(load, [api]);

  if (failed && !result) {
    return <LoadFailed message={strings.requestFailure.loadFailed(strings.requestFailure.managedGroups)} onRetry={() => void load()} />;
  }
  if (!result) return <Spinner />;

  const orgNames = new Map(result.organizations.map((org) => [org.id, org.name]));
  const scopeText = (group: ManagedGroup) =>
    group.kind === "project_group"
      ? strings.managedGroups.scopeProject(group.project_name ?? "")
      : strings.managedGroups.scopeOrganisation(orgNames.get(group.organization_id) ?? "");
  const needle = search.trim().toLowerCase();
  const matching = needle
    ? result.groups.filter((g) => g.name.toLowerCase().includes(needle) || scopeText(g).toLowerCase().includes(needle))
    : result.groups;
  const rows = sortRows(matching, sort, {
    name: (g) => g.name,
    scope: scopeText,
    members: (g) => g.members.length,
    managers: (g) => g.manager_count,
  });
  const columns: DirectoryColumn<ManagedGroup>[] = [
    { key: "name", label: strings.managedGroups.columnName, sortable: true, minWidth: "12rem", render: (g) => <CellText lines={2}>{g.name}</CellText> },
    { key: "scope", label: strings.managedGroups.columnScope, sortable: true, render: (g) => <CellText lines={2}>{scopeText(g)}</CellText> },
    { key: "members", label: strings.managedGroups.columnMembers, sortable: true, render: (g) => g.members.length },
    { key: "managers", label: strings.managedGroups.columnManagers, sortable: true, render: (g) => g.manager_count },
  ];
  if (kindParam && groupIdParam) {
    const open = result.groups.find((g) => g.id === groupIdParam && g.kind === (kindParam === "org-group" ? "org_group" : "project_group"));
    if (!open) {
      return (
        <div className="stack">
          <BackLink to="/my-groups" label={strings.managedGroups.title} />
          <p className="text-muted">{strings.managedGroups.notAvailable}</p>
        </div>
      );
    }
    return (
      <section className="stack" aria-label={strings.managedGroups.details(open.name)}>
        <RecordHeader
          recordLabel={strings.managedGroups.recordLabel}
          title={open.name}
          back={{ to: "/my-groups", label: strings.managedGroups.title }}
        />
        <div className="card stack">
          <ManagedGroupPanelBody group={open} api={api} onChanged={() => void load()} />
        </div>
      </section>
    );
  }

  return (
    <ListPageLayout
      title={strings.managedGroups.title}
      ready
      filter={
        <FilterPanel
          sectionKey="managedGroupsFilters"
          matching={matching.length}
          total={result.groups.length}
          search={search}
          onSearchChange={setSearch}
          searchPlaceholder={strings.managedGroups.search}
        >
          {null}
        </FilterPanel>
      }
    >
      <DirectoryTable
        ariaLabel={strings.managedGroups.table}
        columns={columns}
        rows={rows}
        rowKey={groupKey}
        sort={sort}
        onSort={(key) => setSort((current) => cycleSort(current, key as SortKey))}
        rowHref={groupPath}
        emptyState={
          <p className="text-muted" style={{ margin: 0 }}>
            {result.groups.length === 0 ? strings.managedGroups.empty : strings.managedGroups.noMatch}
          </p>
        }
      />
    </ListPageLayout>
  );
}

/**
 * The body of one group's page: its members and its managers.
 *
 * @param group The group, with its members resolved for display.
 * @param api The calls.
 * @param onChanged Reloads the list after a change.
 */
function ManagedGroupPanelBody({ group, api, onChanged }: { group: ManagedGroup; api: GroupManagersApi; onChanged: () => void }) {
  const strings = useStrings();
  const orgLabel = useOrgLabel();
  const run = useMutation();
  const scope = scopeOf(group);
  const { orgGroups } = usePrincipalDirectory(group.organization_id, undefined, ORG_GROUP_KINDS);
  const nestedLabel = (name: string) =>
    group.kind === "org_group" ? strings.orgAdmin.nestedGroupLabel(name) : strings.admin.viaOrgGroup(name, orgLabel);
  const users = group.members.filter((m) => m.type === "user");
  const nested = group.members.filter((m) => m.type === "org_group");
  const rosters = group.members.filter((m) => m.type === "project");
  const nestedIds = new Set(nested.map((m) => m.id));
  const candidates = orgGroups
    .filter((og) => !nestedIds.has(og.id) && !(group.kind === "org_group" && og.id === group.id))
    .map((og) => ({ id: og.id, label: og.name }));

  async function addMember(member: GroupMemberRef): Promise<boolean> {
    const done = await run(() => api.addMember(scope, member), {
      success: strings.groupManagers.memberAdded, failure: strings.groupManagers.memberAddFailed,
    });
    if (done) onChanged();
    return done;
  }

  async function removeMember(memberId: string) {
    const done = await run(() => api.removeMember(scope, memberId), {
      success: strings.groupManagers.memberRemoved, failure: strings.groupManagers.memberRemoveFailed,
    });
    if (done) onChanged();
  }

  return (
    <div className="stack">
      <GroupMembersEditor
        users={users.map((m) => ({ id: m.id, label: m.label, detail: m.handle ? `@${m.handle}` : null }))}
        nestedGroups={nested.map((m) => ({ id: m.id, label: nestedLabel(m.label) }))}
        usersLocked={group.synced}
        userSearch={{ candidates: [], organizationId: group.organization_id, projectId: group.project_id ?? undefined }}
        onAddUser={(userId) => void addMember({ type: "user", id: userId })}
        onRemoveUser={(userId) => void removeMember(userId)}
        groupCandidates={candidates}
        onAddGroup={(groupId) => addMember({ type: "org_group", id: groupId })}
        onRemoveGroup={(groupId) => void removeMember(groupId)}
      >
        {rosters.length > 0 && (
          <HeadedSection level={4} title={strings.groupManagers.projectRosterTitle} help={strings.help.groupProjectRoster}>
            <ItemRowList
              label={strings.groupManagers.projectRosterTitle}
              emptyName=""
              items={rosters.map((m) => ({ id: m.id, name: strings.admin.viaProjectMembers(m.label) }))}
            />
          </HeadedSection>
        )}
      </GroupMembersEditor>
      <GroupManagersSection scope={scope} groupName={group.name} api={api} onChanged={onChanged} />
      <GroupHistorySection scope={scope} refreshKey={`${group.members.length}:${group.manager_count ?? 0}`} />
    </div>
  );
}
