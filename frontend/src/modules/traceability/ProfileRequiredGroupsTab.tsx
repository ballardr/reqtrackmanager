/**
 * Module: modules/traceability/ProfileRequiredGroupsTab
 *
 * The Required groups tab of a governance profile: the groups every project the profile applies to must hold, with the
 * roles of each, and the controls to add, change and remove them.
 *
 * Responsibilities: load the profile's required groups, show them as a sortable table, and save a change only after the
 * person has seen which projects' access it alters.
 *
 * Design decisions: every change here grants or withdraws project access, so each one is previewed first
 * (`useAccessConfirm`) and removal also asks for confirmation when no project is affected.
 *
 * Dependencies: `profileApi`, `DirectoryTable`, `RequiredGroupModal`, `useAccessConfirm`.
 */
import { Plus } from "lucide-react";
import { useCallback, useState } from "react";

import { ActionMenu } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { HeadedSection } from "../../components/HeadedSection";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilteredRows } from "../../components/FilteredRows";
import { LoadFailed } from "../../components/LoadFailed";
import { Spinner } from "../../components/Spinner";
import { cycleSort } from "../../components/sortState";
import { useToast } from "../../context/ToastContext";
import { useAddRequest } from "../../hooks/useAddRequest";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useMutation } from "../../hooks/useMutation";
import { useUrlSort, useUrlText } from "../../hooks/useUrlFilter";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { profileApi } from "./api";
import { ApproverRoleChips } from "./ApproverRolesField";
import { RequiredGroupModal } from "./RequiredGroupModal";
import { useAccessConfirm } from "./useAccessConfirm";
import type { ProfileRequiredGroups, RequiredGroup, RequiredGroupValues } from "./types";
import { ListMenuItems } from "../../components/ListActions";
import { POLICY_KIND, useProfileKindExport } from "./policyExport";

const SORT_KEYS = ["group", "type", "roles"] as const;

/** @param row A required group. @returns Its name: the organisation group's, or the one the profile defines. */
function groupName(row: RequiredGroup): string {
  return row.org_group_name ?? row.group_name ?? "";
}

/** @param row A required group. @returns Which kind of group it is, as shown. */
function groupType(row: RequiredGroup): string {
  return row.org_group_id === null ? "Project group" : "Organisation group";
}

const SORT_VALUES: Record<string, (row: RequiredGroup) => SortValue> = {
  group: groupName,
  type: groupType,
  roles: (row) => row.roles.map((r) => r.label).join(", "),
};

type Dialog = { kind: "create" } | { kind: "edit"; row: RequiredGroup } | { kind: "remove"; row: RequiredGroup } | null;

/**
 * @param orgId The organisation that owns the profile.
 * @param profileId The profile whose required groups are shown.
 * @param onChanged Called after a change, so the profile's counts are read again.
 */
export function ProfileRequiredGroupsTab({
  orgId, profileId, onChanged,
}: { orgId: string; profileId: string; onChanged?: () => void }) {
  const exportItems = useProfileKindExport(orgId, profileId, [POLICY_KIND.requiredGroups], "required groups");
  const { showToast } = useToast();
  const run = useMutation();
  const { ask, dialog: accessDialog } = useAccessConfirm();
  const [data, setData] = useState<ProfileRequiredGroups | null>(null);
  const [failed, setFailed] = useState(false);
  const addRequest = useAddRequest();
  const [dialog, setDialog] = useState<Dialog>(addRequest === "group" ? { kind: "create" } : null);
  const [sort, setSort] = useUrlSort(SORT_KEYS);
  const [search, setSearch] = useUrlText("group_search");

  const load = useCallback(async () => {
    setFailed(false);
    try {
      setData(await profileApi.requiredGroups(orgId, profileId));
    } catch {
      setFailed(true);
    }
  }, [orgId, profileId]);
  useLoadOnChange(load, [orgId, profileId]);

  async function save(values: RequiredGroupValues, existing: RequiredGroup | undefined): Promise<boolean> {
    const change = { required_group: { required_group_id: existing?.id, group: values } };
    if (!(await ask(() => profileApi.previewAccess(orgId, profileId, change)))) return false;
    setData(
      existing
        ? await profileApi.updateRequiredGroup(orgId, profileId, existing.id, values)
        : await profileApi.addRequiredGroup(orgId, profileId, values),
    );
    showToast(existing ? "Required group saved." : "Required group added.");
    setDialog(null);
    onChanged?.();
    return true;
  }

  async function remove(row: RequiredGroup) {
    setDialog(null);
    await run(
      async () => {
        if (!(await ask(() => profileApi.previewAccess(orgId, profileId, { remove_required_group_id: row.id })))) return;
        setData(await profileApi.removeRequiredGroup(orgId, profileId, row.id));
        showToast("Required group removed.");
        onChanged?.();
      },
      { failure: "Could not remove the required group." },
    );
  }

  if (failed && !data) return <LoadFailed message="The required groups could not be loaded." onRetry={() => void load()} />;
  if (!data) return <Spinner />;

  const columns: DirectoryColumn<RequiredGroup>[] = [
    { key: "group", label: "Group", sortable: true, minWidth: "12rem", render: (row) => <CellText lines={2}>{groupName(row)}</CellText> },
    { key: "type", label: "Type", sortable: true, render: (row) => <Badge>{groupType(row)}</Badge> },
    { key: "roles", label: "Roles", sortable: true, minWidth: "12rem", render: (row) => <ApproverRoleChips roles={row.roles} /> },
    {
      key: "actions", label: <span className="sr-only">Actions</span>, width: "3rem",
      render: (row) => (
        <ActionMenu
          triggerLabel={`Actions for ${groupName(row)}`}
          items={[
            { label: "Edit required group", onSelect: () => setDialog({ kind: "edit", row }) },
            { label: "Remove requirement", danger: true, onSelect: () => setDialog({ kind: "remove", row }) },
          ]}
        />
      ),
    },
  ];

  return (
    <div className="stack">
      <HeadedSection
        title="Required groups"
        actions={(
          <>
            <button type="button" className="btn btn-primary" onClick={() => setDialog({ kind: "create" })}>
              <Plus size={16} aria-hidden="true" /> Add required group
            </button>
            <ListMenuItems items={exportItems} />
          </>
        )}
      >
        <FilteredRows
          sectionKey="traceability.profileRequiredGroups" rows={data.groups} noun="required groups" search={search} onSearch={setSearch}
          searchPlaceholder="Search by group" searchText={(row) => [groupName(row)]}
        >
          {(matching) => (
            <DirectoryTable
              ariaLabel="Required groups" columns={columns} rows={sortRows(matching, sort, SORT_VALUES)} rowKey={(row) => row.id}
              sort={sort} onSort={(key) => setSort((current) => cycleSort(current, key as (typeof SORT_KEYS)[number]))}
              emptyState={<p className="text-muted">This profile requires no group.</p>}
            />
          )}
        </FilteredRows>
      </HeadedSection>
      {(dialog?.kind === "create" || dialog?.kind === "edit") && (
        <RequiredGroupModal
          orgId={orgId} options={data.role_options} initial={dialog.kind === "edit" ? dialog.row : undefined}
          onSave={(values) => save(values, dialog.kind === "edit" ? dialog.row : undefined)} onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "remove" && (
        <ConfirmDialog
          title="Remove requirement"
          message={`Stop requiring ${groupName(dialog.row)}? The roles it gave are withdrawn, and a project group the profile defined stays with its members.`}
          confirmLabel="Remove requirement" onConfirm={() => void remove(dialog.row)} onCancel={() => setDialog(null)}
        />
      )}
      {accessDialog}
    </div>
  );
}
