/**
 * Module: modules/traceability/ProfilePage
 *
 * One governance profile inside the organisation's Profiles section, or inside a project's Own profiles section (the
 * profile pages are the same component; only the list the header switches among and the back label differ): the record
 * header (name with a switcher to the owner's other profiles, mode, a Profiles back control) over a tab for the profile's Overview (details, reach, exemptions, effect on projects) and one tab per policy
 * part (Required groups, Lifecycle, Approval, Review, Baseline, Rules, Matrices).
 *
 * Responsibilities:
 * - Load the profile with its effect on projects; show a not-found message when it does not exist, never a spinner.
 * - Offer a policy tab only while its part is switched on for the organisation (the API refuses the tab's calls otherwise).
 * - Keep the active tab in the address and fall back to Overview when the address names a tab that is not offered.
 *
 * Design decisions: the tab bodies are separate components that own their data, so a tab loads only when opened. The
 * header refreshes from the Overview tab's `onChange`, so a rename or mode change shows at once.
 *
 * Dependencies: `profileApi`, `RecordHeader`, `Tabs`, the tab components.
 */
import { useCallback, useId, useState } from "react";

import { api, ApiError } from "../../api/client";
import type { OrgEnabledModule } from "../../api/types";
import { Badge } from "../../components/Badge";
import { EntitySwitcher, type EntitySwitcherOption } from "../../components/EntitySwitcher";
import { LoadFailed } from "../../components/LoadFailed";
import { RecordHeader } from "../../components/RecordHeader";
import { Spinner } from "../../components/Spinner";
import { Tabs, tabPanelProps, type TabDef } from "../../components/Tabs";
import { useStrings } from "../../context/TerminologyContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useUrlChoice } from "../../hooks/useUrlFilter";
import { ownProfileApi, profileApi } from "./api";
import { ProfileApprovalTab } from "./ProfileApprovalTab";
import { ProfileBaselineTab } from "./ProfileBaselineTab";
import { ProfileLifecycleTab } from "./ProfileLifecycleTab";
import { ProfileMatricesTab } from "./ProfileMatricesTab";
import { ProfileOverviewTab } from "./ProfileOverviewTab";
import { ProfileRequiredGroupsTab } from "./ProfileRequiredGroupsTab";
import { ProfileConfigurationTab } from "./ProfileConfigurationTab";
import { ProfileLinkReviewTab } from "./ProfileLinkReviewTab";
import { ProfileReviewTab } from "./ProfileReviewTab";
import { ProfileRulesTab } from "./ProfileRulesTab";
import { PolicyExportScopeProvider } from "./PolicyExportScopeProvider";
import { PROFILE_MODE_LABEL, PROFILE_MODE_TONE, type ProfileDetail } from "./types";

type TabKey = "overview" | "groups" | "lifecycle" | "approval" | "review" | "link_review" | "baseline" | "configuration" | "rules" | "matrices";

/** The address parameter that names the opened profile in a project's Own profiles section. */
export const OWN_PROFILE_PARAM = "own_profile";

const TAB_KEYS: readonly TabKey[] = ["overview", "groups", "lifecycle", "approval", "review", "link_review", "baseline", "configuration", "rules", "matrices"];

/** Every tab with its label and the sub-component that has to be on for it (none for Overview). */
const TABS: { key: TabKey; label: string; subComponent: string | null }[] = [
  { key: "overview", label: "Overview", subComponent: null },
  { key: "groups", label: "Required groups", subComponent: "required_groups" },
  { key: "lifecycle", label: "Lifecycle", subComponent: "lifecycle_policies" },
  { key: "approval", label: "Approval", subComponent: "approval_policies" },
  { key: "review", label: "Review", subComponent: "review_policies" },
  { key: "link_review", label: "Link review", subComponent: "review_policies" },
  { key: "baseline", label: "Baseline", subComponent: "baseline_policies" },
  { key: "configuration", label: "Configuration", subComponent: "baseline_policies" },
  { key: "rules", label: "Rules", subComponent: "traceability_rules" },
  { key: "matrices", label: "Matrices", subComponent: "traceability_matrices" },
];

/**
 * @param orgId The organisation the profile belongs to.
 * @param profileId The profile to show.
 * @param onBack Returns to the profile list.
 * @param ownerProjectId The project that owns the profile, when a project does: the list and back label are that project's.
 */
export function ProfilePage({
  orgId, profileId, onBack, ownerProjectId,
}: { orgId: string; profileId: string; onBack: () => void; ownerProjectId?: string }) {
  const listLabel = ownerProjectId === undefined ? "Profiles" : "Own profiles";
  const strings = useStrings();
  const idPrefix = useId();
  const [profile, setProfile] = useState<ProfileDetail | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "missing" | "failed">("loading");
  const [enabled, setEnabled] = useState<Set<string> | null>(null);
  const [tabParam, setTab] = useUrlChoice("tab", TAB_KEYS);

  const load = useCallback(async () => {
    try {
      // The member-readable module list: a governance delegate cannot read the administrator's sub-component list.
      const [loaded, modules] = await Promise.all([
        profileApi.get(orgId, profileId),
        api.get<OrgEnabledModule[]>(`/api/v1/orgs/${orgId}/enabled-modules`),
      ]);
      setProfile(loaded);
      const off = new Set(modules.find((m) => m.module_key === "traceability")?.disabled_sub_components);
      setEnabled(new Set(TABS.flatMap((tab) => (tab.subComponent && !off.has(tab.subComponent) ? [tab.subComponent] : []))));
      setState("ready");
    } catch (err) {
      setState(err instanceof ApiError && err.status === 404 ? "missing" : "failed");
    }
  }, [orgId, profileId]);
  useLoadOnChange(load, [orgId, profileId]);

  if (state === "loading") return <Spinner />;
  if (state === "missing") {
    return (
      <div className="stack">
        <RecordHeader headingLevel="h2" recordLabel="Profile" title="Profile not found" back={{ onClick: onBack, label: listLabel }} />
        <p role="alert">This profile does not exist or has been deleted.</p>
      </div>
    );
  }
  if (state === "failed" || !profile || !enabled) {
    return <LoadFailed message={strings.requestFailure.loadFailed("The profile")} onRetry={() => { setState("loading"); void load(); }} />;
  }

  const loadProfileOptions = async (): Promise<EntitySwitcherOption[]> =>
    (ownerProjectId === undefined ? await profileApi.list(orgId) : (await ownProfileApi.list(ownerProjectId)).profiles).map((p) => ({
      id: p.id, label: p.name, href: `?${ownerProjectId === undefined ? "profile" : OWN_PROFILE_PARAM}=${p.id}`,
    }));
  const offered = TABS.filter((tab) => tab.subComponent === null || enabled.has(tab.subComponent));
  const tabs: TabDef<TabKey>[] = offered.map(({ key, label }) => ({ key, label }));
  const active: TabKey = tabParam !== "" && offered.some((tab) => tab.key === tabParam) ? tabParam : "overview";

  return (
    <div className="stack">
      <RecordHeader
        headingLevel="h2" recordLabel="Profile" title={profile.name}
        badges={<Badge tone={PROFILE_MODE_TONE[profile.mode]}>{PROFILE_MODE_LABEL[profile.mode]}</Badge>}
        subtitle={profile.description || undefined}
        titleAddon={<EntitySwitcher label="Switch profile" currentId={profile.id} loadOptions={loadProfileOptions} reloadKey={profile.name} />}
        back={{ onClick: onBack, label: listLabel }}
      />
      <Tabs idPrefix={idPrefix} tabs={tabs} active={active} onChange={setTab} />
      <PolicyExportScopeProvider ownerProjectId={ownerProjectId}>
        <div {...tabPanelProps(idPrefix, active)} className="stack">
          {active === "overview" && <ProfileOverviewTab orgId={orgId} profile={profile} onChange={setProfile} />}
          {active === "groups" && <ProfileRequiredGroupsTab orgId={orgId} profileId={profileId} onChanged={() => void load()} />}
          {active === "lifecycle" && <ProfileLifecycleTab orgId={orgId} profileId={profileId} />}
          {active === "approval" && <ProfileApprovalTab orgId={orgId} profileId={profileId} />}
          {active === "review" && <ProfileReviewTab orgId={orgId} profileId={profileId} />}
          {active === "link_review" && <ProfileLinkReviewTab orgId={orgId} profileId={profileId} />}
          {active === "baseline" && <ProfileBaselineTab orgId={orgId} profileId={profileId} />}
          {active === "configuration" && <ProfileConfigurationTab orgId={orgId} profileId={profileId} />}
          {active === "rules" && <ProfileRulesTab orgId={orgId} profileId={profileId} />}
          {active === "matrices" && <ProfileMatricesTab orgId={orgId} profileId={profileId} />}
        </div>
      </PolicyExportScopeProvider>
    </div>
  );
}
