/**
 * Module: modules/traceability/OrgGrantAuthorityPanel
 *
 * The Required groups section of Organisation Administration: whether widening a required group needs the right to
 * grant its roles, with the required groups in place.
 *
 * Responsibilities:
 * - Read and save the setting (`grantAuthorityApi`), asking for confirmation before it is switched off.
 * - List each required group with its profile, the profile's mode and its roles.
 *
 * Design decisions: only an organisation administrator can change the setting, so for anyone else the switch is shown
 * unavailable with the reason beside it. Switching it on withdraws nothing, which is why the groups in place are listed
 * on the same screen.
 *
 * Dependencies: `grantAuthorityApi`, `SettingsForm`, `DirectoryTable`.
 */
import { useCallback, useState } from "react";

import { labelOptions } from "../../utils/labelOptions";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilteredRows } from "../../components/FilteredRows";
import { ToggleField } from "../../components/FormFields";
import { HeadedSection } from "../../components/HeadedSection";
import { LoadFailed } from "../../components/LoadFailed";
import { SettingsForm } from "../../components/SettingsForm";
import { Spinner } from "../../components/Spinner";
import { cycleSort } from "../../components/sortState";
import { useStrings } from "../../context/TerminologyContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useUrlChoice, useUrlSort, useUrlText } from "../../hooks/useUrlFilter";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { grantAuthorityApi } from "./api";
import { GOVERNANCE_HELP } from "./help";
import { PROFILE_MODE_LABEL, PROFILE_MODE_TONE, type GrantAuthority, type GrantAuthorityGroup, type ProfileMode } from "./types";

const SORT_KEYS = ["group", "profile", "mode", "roles"] as const;
const SORT_VALUES: Record<string, (row: GrantAuthorityGroup) => SortValue> = {
  group: (row) => row.group_name,
  profile: (row) => row.profile_name,
  mode: (row) => PROFILE_MODE_LABEL[row.mode],
  roles: (row) => row.roles.join(", "),
};

const COLUMNS: DirectoryColumn<GrantAuthorityGroup>[] = [
  {
    key: "group", label: "Group", sortable: true, minWidth: "12rem",
    render: (row) => <CellText lines={2}>{row.group_name}</CellText>,
  },
  { key: "profile", label: "Profile", sortable: true, render: (row) => <CellText lines={2}>{row.profile_name}</CellText> },
  {
    key: "mode", label: "Mode", sortable: true,
    render: (row) => <Badge tone={PROFILE_MODE_TONE[row.mode]}>{PROFILE_MODE_LABEL[row.mode]}</Badge>,
  },
  { key: "roles", label: "Roles", sortable: true, render: (row) => <CellText lines={2}>{row.roles.join(", ")}</CellText> },
];

/**
 * @param orgId The organisation whose setting is edited.
 */
export function OrgGrantAuthorityPanel({ orgId }: { orgId: string }) {
  const strings = useStrings();
  const [saved, setSaved] = useState<GrantAuthority | null>(null);
  const [required, setRequired] = useState(false);
  const [failed, setFailed] = useState(false);
  const [sort, setSort] = useUrlSort(SORT_KEYS);
  const [search, setSearch] = useUrlText("group_search");
  const [mode, setMode] = useUrlChoice("group_mode", Object.keys(PROFILE_MODE_LABEL) as ProfileMode[]);

  const load = useCallback(async () => {
    try {
      const loaded = await grantAuthorityApi.get(orgId);
      setSaved(loaded);
      setRequired(loaded.required);
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [orgId]);
  useLoadOnChange(load, [orgId]);

  if (failed && !saved) {
    return <LoadFailed message={strings.requestFailure.loadFailed("The required group setting")} onRetry={() => { setFailed(false); void load(); }} />;
  }
  if (!saved) return <Spinner />;

  async function save() {
    const updated = await grantAuthorityApi.set(orgId, required);
    setSaved(updated);
    setRequired(updated.required);
  }

  return (
    <div className="stack">
      <HeadedSection title="Right to grant">
        <SettingsForm
          dirty={required !== saved.required} onSave={save} successMessage="The required group setting is saved."
          confirm={{
            when: saved.required && !required,
            title: "Stop checking the right to grant",
            message: "Anyone who manages organisation governance will be able to give access to projects through required groups, including roles they could not grant themselves.",
            confirmLabel: "Stop checking",
          }}
        >
          <ToggleField
            label="Require the right to grant a group's roles" help={GOVERNANCE_HELP.grantAuthority}
            checked={required} onChange={setRequired}
            unavailableReason={saved.can_change ? null : "Only an organisation administrator can change this."}
            hint={saved.can_change ? undefined : "Only an organisation administrator can change this."}
          />
        </SettingsForm>
      </HeadedSection>
      <HeadedSection title="Required groups in place">
        <FilteredRows
          sectionKey="traceability.requiredGroupsInPlace" rows={saved.groups} noun="required groups" search={search} onSearch={setSearch}
          searchPlaceholder="Search by group, profile or role" searchText={(row) => [row.group_name, row.profile_name, ...row.roles]}
          choices={[
            {
              key: "mode", label: "Mode", help: GOVERNANCE_HELP.profileMode, allLabel: "All modes", value: mode, onChange: setMode,
              options: labelOptions(PROFILE_MODE_LABEL), of: (row) => row.mode,
            },
          ]}
        >
          {(matching) => (
            <DirectoryTable
              ariaLabel="Required groups in place"
              columns={COLUMNS}
              rows={sortRows(matching, sort, SORT_VALUES)}
              rowKey={(row) => row.required_group_id}
              sort={sort}
              onSort={(key) => setSort((current) => cycleSort(current, key as (typeof SORT_KEYS)[number]))}
              emptyState={<p className="text-muted">No profile requires a group.</p>}
            />
          )}
        </FilteredRows>
      </HeadedSection>
    </div>
  );
}
