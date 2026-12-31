/**
 * Module: modules/traceability/ProfilePolicyPanel
 *
 * A governance profile read as it applies to one project, in a side panel: its mode and effect, the kinds of policy it
 * holds (each opening where the project reads what applies), the groups it requires and the people who can change it.
 *
 * Responsibilities:
 * - `ProfilePolicyView` draws the content; `ProfilePolicyPanel` loads it and wraps it in a side panel.
 * - Load the profile through the project's own route (`projectGovernanceApi.profileInProject`), which any member of a
 *   project the profile reaches may read, so a project subject to a policy can read that policy.
 * - Offer the profile's own page only to a person who may manage it (`can_open`).
 *
 * Design decisions: it shows nothing the project could not already see (what the profile does for it); the profile's
 * targets and exemptions for other projects stay on the organisation's profile page. The panel is read-only; changing a
 * profile stays on its own page.
 *
 * Dependencies: `projectGovernanceApi`, `SidePanel`, `HeadedSection`, `DirectoryTable`, `overviewText`.
 */
import { useCallback, useState } from "react";
import { Link } from "react-router-dom";

import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { HeadedSection } from "../../components/HeadedSection";
import { LoadFailed } from "../../components/LoadFailed";
import { SidePanel } from "../../components/SidePanel";
import { Spinner } from "../../components/Spinner";
import { cycleSort, type SortState } from "../../components/sortState";
import { Tooltip } from "../../components/Tooltip";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { projectGovernanceApi } from "./api";
import { changersText } from "./overviewText";
import { governanceRowPath } from "./paths";
import {
  PROFILE_MODE_DESCRIPTION, PROFILE_MODE_LABEL, PROFILE_MODE_TONE, PROFILE_OUTCOME_LABEL, PROFILE_OUTCOME_TONE,
  type ProfileSetting, type ProjectProfileView,
} from "./types";

type SettingSort = SortState<"name" | "count"> | null;

const SORT_VALUES: Record<string, (row: ProfileSetting) => SortValue> = { name: (row) => row.name, count: (row) => row.count };

/** @param view A profile read in a project. @returns The address of the profile's own page. */
function profilePagePath(view: ProjectProfileView): string {
  if (view.owner_project_id !== null) return `/projects/${view.owner_project_id}/admin/governance/governance-own-profiles?own_profile=${view.id}`;
  return `/orgs/${view.organization_id}/admin/governance/governance-profiles?profile=${view.id}`;
}

/**
 * The profile's content: mode, effect, the policy it holds, required groups and who can change it.
 *
 * @param view The profile read in the project.
 * @param projectId The project the profile reaches.
 */
export function ProfilePolicyView({ view, projectId }: { view: ProjectProfileView; projectId: string }) {
  const [sort, setSort] = useState<SettingSort>(null);
  const columns: DirectoryColumn<ProfileSetting>[] = [
    { key: "name", label: "Policy", sortable: true, minWidth: "10rem", render: (row) => <CellText lines={2}>{row.name}</CellText> },
    { key: "count", label: "Rows", sortable: true, width: "5rem", render: (row) => row.count },
  ];
  return (
    <div className="stack">
      <div className="row" style={{ gap: "var(--space-3)" }}>
        <Tooltip label={PROFILE_MODE_DESCRIPTION[view.mode]} wrap>
          <Badge tone={PROFILE_MODE_TONE[view.mode]}>{PROFILE_MODE_LABEL[view.mode]}</Badge>
        </Tooltip>
        <Badge tone={PROFILE_OUTCOME_TONE[view.outcome]}>{PROFILE_OUTCOME_LABEL[view.outcome]}</Badge>
      </div>
      {view.description && <p style={{ overflowWrap: "anywhere" }}>{view.description}</p>}
      <p className="text-muted" style={{ overflowWrap: "anywhere" }}>Defined by {view.owner_project_name ?? "the organisation"}.</p>

      <HeadedSection title="What it sets" help="The kinds of policy this profile holds and how many rows of each. Open one to read what applies to this project and where each part comes from.">
        {/* filter-not-needed: one row per kind of policy, a fixed set */}
        <DirectoryTable
          ariaLabel={`Policy held by ${view.name}`}
          columns={columns}
          rows={sortRows(view.settings, sort, SORT_VALUES)}
          rowKey={(row) => row.key}
          rowHref={(row) => governanceRowPath(projectId, row.row_key)}
          sort={sort}
          onSort={(key) => setSort((current) => cycleSort(current, key as "name" | "count"))}
          emptyState={<p className="text-muted">This profile holds no policy.</p>}
        />
      </HeadedSection>

      {view.required_groups.length > 0 && (
        <HeadedSection title="Required groups" help="The groups this profile gives to every project it applies to, and the roles each group holds here.">
          <ul className="stack" style={{ margin: 0, paddingLeft: "var(--space-5)" }}>
            {view.required_groups.map((group) => (
              <li key={group.name} style={{ overflowWrap: "anywhere" }}>{group.name} ({group.roles.join(", ")})</li>
            ))}
          </ul>
        </HeadedSection>
      )}

      <HeadedSection title="Who can change it" help="The people who hold the right that changes this profile: the first ten by name, then a count. Names appear only to people who may see member roles in the project that owns the profile, or in this project for an organisation profile.">
        <p style={{ overflowWrap: "anywhere" }}>{changersText(view.changers, view.can_open)}</p>
        {!view.changers.names_hidden && <p className="text-muted">Right: {view.changers.right}.</p>}
      </HeadedSection>

      {view.can_open && <Link to={profilePagePath(view)}>Open the profile page</Link>}
    </div>
  );
}

/**
 * @param projectId The project the profile reaches.
 * @param profileId The profile to read.
 * @param onClose Closes the panel.
 */
export function ProfilePolicyPanel({ projectId, profileId, onClose }: { projectId: string; profileId: string; onClose: () => void }) {
  const [view, setView] = useState<ProjectProfileView | null>(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(async () => {
    try {
      setView(await projectGovernanceApi.profileInProject(projectId, profileId));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [projectId, profileId]);
  useLoadOnChange(load, [projectId, profileId]);

  return (
    <SidePanel title={view?.name ?? "Profile"} onClose={onClose} wide>
      {failed && !view && <LoadFailed message="The profile could not be loaded." onRetry={() => { setFailed(false); void load(); }} />}
      {!view && !failed && <Spinner />}
      {view && <ProfilePolicyView view={view} projectId={projectId} />}
    </SidePanel>
  );
}
