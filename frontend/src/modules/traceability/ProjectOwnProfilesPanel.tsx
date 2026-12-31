/**
 * Module: modules/traceability/ProjectOwnProfilesPanel
 *
 * The Project Administration section "Own profiles": the governance profiles this project owns, each reaching the project
 * and the projects nested in it, as a sortable table with a New profile button, and, when the address names a profile
 * (`?own_profile=<id>`), that profile's page in its place.
 *
 * Responsibilities:
 * - List each profile with its mode, the projects it reaches, its exemptions and a summary of the policy it holds.
 * - Create a profile through `ProfileFormModal` and open it; delete one after a confirmation that names what is removed.
 * - Say, in place of the New profile control, that the organisation does not let the project define profiles and what
 *   decided it; the profiles already held are kept and listed, and can still be removed.
 * - Keep the opened profile in the address, so a profile page is bookmarkable and Back returns to the list.
 *
 * Design decisions: the profile page is the organisation's `ProfilePage` given the owning project, so the project's
 * profiles have every tab the organisation's have and no second copy of them. The table is the organisation list's shape.
 *
 * Dependencies: `ownProfileApi`, `profileApi`, `DirectoryTable`, `ConfirmDialog`, `useMutation`, `ProfilePage`.
 */
import { useCallback, useMemo, useState } from "react";

import { labelOptions } from "../../utils/labelOptions";
import { ActionMenu } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilteredRows } from "../../components/FilteredRows";
import { HeadingToolbar } from "../../components/headingActions";
import { ListActionsMenu, ListMenuItems } from "../../components/ListActions";
import { LoadFailed } from "../../components/LoadFailed";
import { RecordSectionCard } from "../../components/RecordSectionCard";
import { Spinner } from "../../components/Spinner";
import { cycleSort } from "../../components/sortState";
import { useStrings } from "../../context/TerminologyContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useToast } from "../../context/ToastContext";
import { useMutation } from "../../hooks/useMutation";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { useUrlChoice, useUrlSort, useUrlText } from "../../hooks/useUrlFilter";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { ownProfileApi, profileApi } from "./api";
import { GOVERNANCE_HELP } from "./help";
import { PolicyFileExportModal } from "./PolicyFileExportModal";
import { PolicySummaryModal } from "./PolicySummaryModal";
import { PolicyFileImportModal } from "./PolicyFileImportModal";
import { ProfileFormModal } from "./ProfileFormModal";
import { OWN_PROFILE_PARAM, ProfilePage } from "./ProfilePage";
import { requiresGroups } from "./profileOptions";
import { PROFILE_MODE_LABEL, PROFILE_MODE_TONE, type OwnProfiles, type Profile, type ProfileMode } from "./types";

const SORT_KEYS = ["name", "mode", "reaches", "exemptions", "policy"] as const;

/** @param profile A profile. @returns The projects it reaches as the table shows them. */
function reachesText(profile: Profile): string {
  if (profile.target_kind === "all_projects") return "This project and its nested projects";
  const count = profile.targets.length;
  return count === 1 ? "1 project" : `${count} projects`;
}

/** @param profile A profile. @returns A summary of the policy it holds ("Approval policy 2, Review policy 1"), or "None". */
function policyText(profile: Profile): string {
  const held = profile.contributions.filter((c) => c.count > 0).map((c) => `${c.name} ${c.count}`);
  return held.length > 0 ? held.join(", ") : "None";
}

const SORT_VALUES: Record<string, (row: Profile) => SortValue> = {
  name: (row) => row.name,
  mode: (row) => PROFILE_MODE_LABEL[row.mode],
  reaches: reachesText,
  exemptions: (row) => row.exemptions.length,
  policy: policyText,
};

/**
 * @param projectId The project whose own profiles are administered.
 */
export function ProjectOwnProfilesPanel({ projectId }: { projectId: string }) {
  const [profileId, setProfileId] = useUrlText(OWN_PROFILE_PARAM);
  return (
    <RecordSectionCard sectionKey="governance-own-profiles" title="Own profiles" recordOpen={profileId !== ""}>
      <OwnProfiles projectId={projectId} profileId={profileId} onOpen={setProfileId} />
    </RecordSectionCard>
  );
}

/**
 * The list of the project's own profiles, or the opened one.
 *
 * @param projectId The project that owns them.
 * @param profileId The opened profile, `""` for the list.
 * @param onOpen Opens a profile, or the list with `""`.
 */
function OwnProfiles({ projectId, profileId, onOpen: setProfileId }: { projectId: string; profileId: string; onOpen: (profileId: string) => void }) {
  const strings = useStrings();
  const run = useMutation();
  const { showToast } = useToast();
  const [sort, setSort] = useUrlSort(SORT_KEYS);
  const [search, setSearch] = useUrlText("profile_search");
  const [mode, setMode] = useUrlChoice("profile_mode", Object.keys(PROFILE_MODE_LABEL) as ProfileMode[]);
  const [data, setData] = useState<OwnProfiles | null>(null);
  const [failed, setFailed] = useState(false);
  const [creating, setCreating] = useState(false);
  const [deleting, setDeleting] = useState<Profile | null>(null);
  const [fileDialog, setFileDialog] = useState<"export" | "import" | "summary" | null>(null);
  const menuItems = useMemo(
    () => [
      { label: "Export policies…", onSelect: () => setFileDialog("export") },
      { label: "Import policies…", onSelect: () => setFileDialog("import") },
      { label: "Export policy summary…", onSelect: () => setFileDialog("summary") },
    ],
    [],
  );

  const columns: DirectoryColumn<Profile>[] = [
    { key: "name", label: "Name", sortable: true, minWidth: "12rem", render: (row) => <CellText lines={2} detail={row.description}>{row.name}</CellText> },
    {
      key: "mode", label: "Mode", sortable: true,
      render: (row) => <Badge tone={PROFILE_MODE_TONE[row.mode]}>{PROFILE_MODE_LABEL[row.mode]}</Badge>,
    },
    { key: "reaches", label: "Reaches", sortable: true, optional: true, render: (row) => <CellText lines={2}>{reachesText(row)}</CellText> },
    { key: "exemptions", label: "Exemptions", sortable: true, optional: true, defaultHidden: true, render: (row) => row.exemptions.length },
    { key: "policy", label: "Policy", sortable: true, optional: true, render: (row) => <CellText lines={2}>{policyText(row)}</CellText> },
    {
      key: "actions", label: <span className="sr-only">Actions</span>, width: "3rem",
      render: (row) => (
        <ActionMenu triggerLabel={`Actions for ${row.name}`} items={[{ label: "Delete profile", danger: true, onSelect: () => setDeleting(row) }]} />
      ),
    },
  ];
  const shown = useOptionalColumns("project_own_profiles", columns, { empty: data?.profiles.length === 0 });

  const load = useCallback(async () => {
    try {
      setData(await ownProfileApi.list(projectId));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [projectId]);
  useLoadOnChange(load, [projectId, profileId === ""]);

  if (failed && !data) {
    return <LoadFailed message={strings.requestFailure.loadFailed("The project's profiles")} onRetry={() => { setFailed(false); void load(); }} />;
  }
  if (!data) return <Spinner />;
  if (profileId !== "") {
    return <ProfilePage orgId={data.organization_id} profileId={profileId} ownerProjectId={projectId} onBack={() => setProfileId("")} />;
  }

  return (
    <div className="stack">
      {!data.can_define && (
        <p role="status">
          The organisation does not let this project define profiles ({data.decided_by}). The profiles below are kept and
          are not in effect; they cannot be added to or changed, only removed.
        </p>
      )}
      <HeadingToolbar>
        {data.can_define && <button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>New profile</button>}
        <ListActionsMenu><ListMenuItems items={menuItems} /></ListActionsMenu>
        {shown.chooser}
      </HeadingToolbar>
      <FilteredRows
        sectionKey="traceability.ownProfiles" rows={data.profiles} noun="profiles" search={search} onSearch={setSearch}
        searchPlaceholder="Search by profile name" searchText={(row) => [row.name, row.description]}
        choices={[
          {
            key: "mode", label: "Mode", help: GOVERNANCE_HELP.profileMode, allLabel: "All modes", value: mode, onChange: setMode,
            options: labelOptions(PROFILE_MODE_LABEL), of: (row) => row.mode,
          },
        ]}
      >
        {(matching) => (
          <DirectoryTable
            ariaLabel="Profiles this project owns"
            columns={shown.columns}
            rows={sortRows(matching, sort, SORT_VALUES)}
            rowKey={(row) => row.id}
            sort={sort}
            onSort={(key) => setSort((current) => cycleSort(current, key as (typeof SORT_KEYS)[number]))}
            onRowClick={(row) => setProfileId(row.id)}
            emptyState={<p className="text-muted">This project owns no governance profile. A profile sets policy once for this project and the projects nested in it.</p>}
          />
        )}
      </FilteredRows>
      {creating && (
        <ProfileFormModal
          orgId={data.organization_id} projectId={projectId} onClose={() => setCreating(false)}
          onCreated={(profile) => { setCreating(false); setProfileId(profile.id); }}
        />
      )}
      {fileDialog === "export" && (
        <PolicyFileExportModal scope={{ kind: "project", projectId }} profiles={data.profiles} onClose={() => setFileDialog(null)} />
      )}
      {fileDialog === "summary" && <PolicySummaryModal scope={{ kind: "project", id: projectId }} onClose={() => setFileDialog(null)} />}
      {fileDialog === "import" && (
        <PolicyFileImportModal
          scope={{ kind: "project", projectId }} existingNames={data.profiles.map((p) => p.name)}
          onClose={() => setFileDialog(null)} onApplied={() => void load()}
        />
      )}
      {deleting && (
        <ConfirmDialog
          title="Delete profile"
          message={`Delete ${deleting.name}? Its targets, exemptions, project choices and policy rows are removed, and the projects it reached stop following its policy. ${requiresGroups(deleting) ? "Access it gave through required groups is withdrawn. " : ""}The managers of those projects are told.`}
          confirmLabel="Delete profile"
          onCancel={() => setDeleting(null)}
          onConfirm={() => {
            const target = deleting;
            setDeleting(null);
            void run(
              async () => {
                await profileApi.remove(data.organization_id, target.id);
                showToast("Profile deleted.");
                await load();
              },
              { failure: "Could not delete the profile." },
            );
          }}
        />
      )}
    </div>
  );
}
