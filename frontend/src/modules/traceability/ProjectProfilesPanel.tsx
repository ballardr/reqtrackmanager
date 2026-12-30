/**
 * Module: modules/traceability/ProjectProfilesPanel
 *
 * The Profiles section of Project Administration: every governance profile of the organisation that reaches the project,
 * what each one does for it and, where the project may choose, whether the profile applies.
 *
 * Responsibilities:
 * - Read the project's profiles (`projectGovernanceApi.profiles`) and draw them as a sortable table, Enforced first.
 * - Draw one switch per profile that says whether it applies. For a Default or Opt-in profile it saves at once with a
 *   toast: a Default profile applies until the project opts out, an Opt-in profile applies once the project opts in.
 *   Clearing the choice is a switch back to the profile's own default. For an Enforced profile it is unavailable, on or,
 *   where the organisation has exempted the project, off.
 * - List the groups each profile requires, and show what a choice would do to the project's access before saving it.
 * - Open a profile's name in a side panel (`ProfilePolicyPanel`) that reads it as it applies to the project.
 *
 * - Offer Export setup and Import setup in the list actions menu for a person who manages the project's governance: the
 *   project's whole governance setup travels in one file (`SetupFileExportModal`, `SetupFileImportModal`). This is the
 *   entry for every project, including one that may not own profiles.
 *
 * Design decisions: the switch is unavailable (with its reason in a tooltip) for an Enforced profile and for a person
 * without the right to manage the project's governance, so every row answers the column's question the same way. What each mode means is in the column's `(?)` help and the tooltips, never in permanent text.
 *
 * Dependencies: `projectGovernanceApi`, `DirectoryTable`, `ToggleSwitch`, `Tooltip`, `useAccessConfirm`.
 */
import { useCallback, useMemo, useState } from "react";

import { labelOptions } from "../../utils/labelOptions";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FieldHelp } from "../../components/FieldHelp";
import { FilteredRows } from "../../components/FilteredRows";
import { HeadingToolbar } from "../../components/headingActions";
import { ListActionsMenu, ListMenuItems } from "../../components/ListActions";
import { LoadFailed } from "../../components/LoadFailed";
import { Spinner } from "../../components/Spinner";
import { cycleSort } from "../../components/sortState";
import { ToggleSwitch } from "../../components/ToggleSwitch";
import { Tooltip } from "../../components/Tooltip";
import { useStrings } from "../../context/TerminologyContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useToast } from "../../context/ToastContext";
import { useMutation } from "../../hooks/useMutation";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { useUrlChoice, useUrlSort, useUrlText } from "../../hooks/useUrlFilter";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { projectGovernanceApi } from "./api";
import { GOVERNANCE_HELP } from "./help";
import { ProfilePolicyPanel } from "./ProfilePolicyPanel";
import { SetupFileExportModal } from "./SetupFileExportModal";
import { SetupFileImportModal } from "./SetupFileImportModal";
import { useAccessConfirm } from "./useAccessConfirm";
import {
  PROFILE_MODE_DESCRIPTION,
  PROFILE_MODE_LABEL,
  PROFILE_MODE_TONE,
  PROFILE_OUTCOME_LABEL,
  PROFILE_OUTCOME_TONE,
  type ProjectProfile,
  type ProjectProfiles,
  type ProfileMode,
  type ProfileOutcome,
} from "./types";

const SORT_KEYS = ["name", "owner", "mode", "outcome", "choice", "groups"] as const;

/** The order of the modes in the table: Enforced, then Default, then Opt-in. */
const MODE_ORDER: Record<ProjectProfile["mode"], number> = { enforced: 0, default: 1, opt_in: 2 };

const SORT_VALUES: Record<string, (row: ProjectProfile) => SortValue> = {
  name: (row) => row.name,
  owner: (row) => ownerText(row),
  mode: (row) => MODE_ORDER[row.mode],
  outcome: (row) => PROFILE_OUTCOME_LABEL[row.outcome],
  choice: (row) => (row.applies ? 1 : 0),
  groups: (row) => groupsText(row),
};

/** @param profile A profile. @returns Who defines it: the organisation, or the project that owns it. */
function ownerText(profile: ProjectProfile): string {
  return profile.owner_project_name ?? "Organisation";
}

/** @param profile A profile. @returns The groups it requires with their roles, one per line, or "None". */
function groupsText(profile: ProjectProfile): string {
  if (profile.required_groups.length === 0) return "None";
  return profile.required_groups.map((g) => `${g.name} (${g.roles.join(", ")})`).join("\n");
}

/**
 * The choice to store when the switch is moved.
 *
 * @param profile A Default or Opt-in profile.
 * @param apply Whether the profile should apply after the change.
 * @returns `false` to opt out of a Default profile, `true` to opt in to an Opt-in profile, `null` to clear the choice.
 */
function choiceFor(profile: ProjectProfile, apply: boolean): boolean | null {
  if (profile.mode === "default") return apply ? null : false;
  return apply ? true : null;
}

/**
 * The reason the choice switch is unavailable, or `null` when it can be used.
 *
 * @param profile The profile the switch belongs to.
 * @param canManage Whether the caller may record the project's choices.
 */
function unavailableReason(profile: ProjectProfile, canManage: boolean): string | null {
  if (!profile.can_choose) {
    return profile.applies
      ? "This profile is enforced. Only an organisation administrator can exempt a project."
      : "The organisation has exempted this project from this profile.";
  }
  if (!canManage) return "Changing a profile choice needs the right to manage this project's governance.";
  return null;
}

/**
 * @param projectId The project whose profiles are shown.
 */
export function ProjectProfilesPanel({ projectId }: { projectId: string }) {
  const strings = useStrings();
  const run = useMutation();
  const { showToast } = useToast();
  const { ask, dialog: accessDialog } = useAccessConfirm();
  const [data, setData] = useState<ProjectProfiles | null>(null);
  const [failed, setFailed] = useState(false);
  const [sort, setSort] = useUrlSort(SORT_KEYS);
  const [search, setSearch] = useUrlText("profile_search");
  const [mode, setMode] = useUrlChoice("profile_mode", Object.keys(PROFILE_MODE_LABEL) as ProfileMode[]);
  const [outcome, setOutcome] = useUrlChoice("profile_effect", Object.keys(PROFILE_OUTCOME_LABEL) as ProfileOutcome[]);
  const [fileDialog, setFileDialog] = useState<"export" | "import" | null>(null);
  const [openProfileId, setOpenProfileId] = useState<string | null>(null);
  const menuItems = useMemo(
    () => [
      { label: "Export setup…", onSelect: () => setFileDialog("export") },
      { label: "Import setup…", onSelect: () => setFileDialog("import") },
    ],
    [],
  );

  const load = useCallback(async () => {
    try {
      setData(await projectGovernanceApi.profiles(projectId));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [projectId]);
  useLoadOnChange(load, [projectId]);

  async function choose(profile: ProjectProfile, apply: boolean) {
    let saved: ProjectProfiles | null = null;
    const choice = choiceFor(profile, apply);
    const ok = await run(
      async () => {
        if (profile.required_groups.length > 0 && !(await ask(() => projectGovernanceApi.previewChoice(projectId, profile.id, choice)))) return;
        saved = await projectGovernanceApi.setChoice(projectId, profile.id, choice);
        showToast(`The choice for ${profile.name} is saved.`);
      },
      { failure: `Could not save the choice for ${profile.name}.` },
    );
    if (ok && saved) setData(saved);
  }

  const columns: DirectoryColumn<ProjectProfile>[] = [
    {
      key: "name", label: "Profile", sortable: true, minWidth: "12rem",
      render: (row) => <CellText lines={2} detail={row.description}>{row.name}</CellText>,
    },
    { key: "owner", label: "Defined by", sortable: true, optional: true, minWidth: "8rem", render: (row) => <CellText lines={2}>{ownerText(row)}</CellText> },
    {
      key: "mode", label: "Mode", sortable: true, optional: true,
      headerAction: <FieldHelp label="Mode" help={GOVERNANCE_HELP.profileMode} />,
      render: (row) => (
        <Tooltip label={PROFILE_MODE_DESCRIPTION[row.mode]} wrap>
          <Badge tone={PROFILE_MODE_TONE[row.mode]}>{PROFILE_MODE_LABEL[row.mode]}</Badge>
        </Tooltip>
      ),
    },
    {
      key: "groups", label: "Required groups", sortable: true, optional: true, minWidth: "12rem",
      headerAction: <FieldHelp label="Required groups" help={GOVERNANCE_HELP.profileRequiredGroups} />,
      render: (row) => <CellText lines={3}>{groupsText(row)}</CellText>,
    },
    {
      key: "outcome", label: "Effect on this project", sortable: true,
      render: (row) => <Badge tone={PROFILE_OUTCOME_TONE[row.outcome]}>{PROFILE_OUTCOME_LABEL[row.outcome]}</Badge>,
    },
    {
      key: "choice", label: "Applies to this project", sortable: true,
      headerAction: <FieldHelp label="Applies to this project" help={GOVERNANCE_HELP.profileChoice} />,
      render: (row) => {
        const reason = unavailableReason(row, data?.can_manage === true);
        return (
          <ToggleSwitch
            label={`${row.name} applies to this project`}
            checked={row.applies}
            unavailableReason={reason}
            onChange={(next) => void choose(row, next)}
          />
        );
      },
    },
  ];
  const shown = useOptionalColumns("project_governance_profiles", columns, { empty: data?.profiles.length === 0 });

  if (failed && !data) {
    return <LoadFailed message={strings.requestFailure.loadFailed("The governance profiles")} onRetry={() => { setFailed(false); void load(); }} />;
  }
  if (!data) return <Spinner />;

  return (
    <div className="stack">
      <HeadingToolbar>
        {data.can_manage && <ListActionsMenu><ListMenuItems items={menuItems} /></ListActionsMenu>}
        {shown.chooser}
      </HeadingToolbar>
      <FilteredRows
        sectionKey="traceability.projectProfiles" rows={data.profiles} noun="profiles" search={search} onSearch={setSearch}
        searchPlaceholder="Search by profile, owner or group" searchText={(row) => [row.name, row.description, ownerText(row), groupsText(row)]}
        choices={[
          {
            key: "mode", label: "Mode", help: GOVERNANCE_HELP.profileMode, allLabel: "All modes", value: mode, onChange: setMode,
            options: labelOptions(PROFILE_MODE_LABEL), of: (row) => row.mode,
          },
          {
            key: "outcome", label: "Effect on this project", allLabel: "All effects", value: outcome, onChange: setOutcome,
            options: labelOptions(PROFILE_OUTCOME_LABEL).filter((option) => data.profiles.some((row) => row.outcome === option.value)),
            of: (row) => row.outcome,
          },
        ]}
      >
        {(matching) => (
          <DirectoryTable
            ariaLabel="Governance profiles that reach this project"
            columns={shown.columns}
            rows={sortRows(matching, sort, SORT_VALUES)}
            rowKey={(row) => row.id}
            onRowClick={(row) => setOpenProfileId(row.id)}
            sort={sort}
            onSort={(key) => setSort((current) => cycleSort(current, key as (typeof SORT_KEYS)[number]))}
            emptyState={<p className="text-muted">No governance profile reaches this project.</p>}
          />
        )}
      </FilteredRows>
      {fileDialog === "export" && <SetupFileExportModal scope={{ kind: "project", projectId }} onClose={() => setFileDialog(null)} />}
      {fileDialog === "import" && (
        <SetupFileImportModal
          scope={{ kind: "project", projectId }} existingNames={data.profiles.filter((p) => p.owner_project_id === projectId).map((p) => p.name)}
          onClose={() => setFileDialog(null)} onApplied={() => void load()}
        />
      )}
      {openProfileId !== null && <ProfilePolicyPanel projectId={projectId} profileId={openProfileId} onClose={() => setOpenProfileId(null)} />}
      {accessDialog}
    </div>
  );
}
