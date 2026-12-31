/**
 * Module: modules/traceability/ProfilePage
 *
 * One governance profile inside the organisation's Profiles section, or inside a project's Own profiles section (the
 * profile pages are the same component; only the list the header switches among and the back label differ): the record
 * header (name with a switcher to the owner's other profiles, mode, a Profiles back control) over a tab for the profile's
 * Overview (what it sets, details, reach, exemptions, effect on projects) and tabs for its policy parts, ordered by use:
 * Rules, Matrices, Approval, Lifecycle and review, Baseline and Required setup.
 *
 * Responsibilities:
 * - Load the profile with its effect on projects; show a not-found message when it does not exist, never a spinner.
 * - Offer a policy part, and its tab, only while it is switched on for the organisation (the API refuses its calls otherwise).
 * - Keep the active tab in the address and fall back to Overview when the address names a tab that is not offered.
 *
 * Design decisions: the part bodies are separate components that own their data, so a part loads only when its tab opens.
 * A tab that holds similar settings heads each part with its name and a `(?)`. The
 * header refreshes from the Overview tab's `onChange`, so a rename or mode change shows at once.
 *
 * Dependencies: `profileApi`, `RecordHeader`, `Tabs`, the tab components.
 */
import { useCallback, useId, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api, ApiError } from "../../api/client";
import type { OrgEnabledModule } from "../../api/types";
import { Badge } from "../../components/Badge";
import { EntitySwitcher, type EntitySwitcherOption } from "../../components/EntitySwitcher";
import { HeadedSection } from "../../components/HeadedSection";
import { LoadFailed } from "../../components/LoadFailed";
import { RecordHeader } from "../../components/RecordHeader";
import { Spinner } from "../../components/Spinner";
import { Tabs, tabPanelProps, type TabDef } from "../../components/Tabs";
import { useStrings } from "../../context/TerminologyContext";
import { ADD_PARAM } from "../../hooks/useAddRequest";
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
import { ProfileSetsList, type ProfilePartTab } from "./ProfileSetsList";
import { ProfileRulesTab } from "./ProfileRulesTab";
import { PolicyExportScopeProvider } from "./PolicyExportScopeProvider";
import { TAB_HELP } from "./profileTabHelp";
import { PROFILE_MODE_LABEL, PROFILE_MODE_TONE, type ProfileDetail } from "./types";

type TabKey = "overview" | "rules" | "matrices" | "approval" | "lifecycle_review" | "baseline" | "setup";

/** The address parameter that names the opened profile in a project's Own profiles section. */
export const OWN_PROFILE_PARAM = "own_profile";

/** The tabs in order of use, the most used first. */
const TABS: { key: TabKey; label: string }[] = [
  { key: "overview", label: "Overview" },
  { key: "rules", label: "Rules" },
  { key: "matrices", label: "Matrices" },
  { key: "approval", label: "Approval" },
  { key: "lifecycle_review", label: "Lifecycle and review" },
  { key: "baseline", label: "Baseline" },
  { key: "setup", label: "Required setup" },
];

const TAB_KEYS: readonly TabKey[] = TABS.map((tab) => tab.key);

/** Released addresses that name a part drawn inside a tab of another name; each opens that tab. */
const PART_ADDRESSES: Record<string, TabKey> = { lifecycle: "lifecycle_review", review: "lifecycle_review", groups: "setup" };

/** The tab each policy part is drawn on, and the sub-component that has to be on for the part. */
const PARTS: Record<ProfilePartTab, { tab: TabKey; subComponent: string }> = {
  rules: { tab: "rules", subComponent: "traceability_rules" },
  matrices: { tab: "matrices", subComponent: "traceability_matrices" },
  approval: { tab: "approval", subComponent: "approval_policies" },
  lifecycle: { tab: "lifecycle_review", subComponent: "lifecycle_policies" },
  review: { tab: "lifecycle_review", subComponent: "review_policies" },
  link_review: { tab: "lifecycle_review", subComponent: "review_policies" },
  baseline: { tab: "baseline", subComponent: "baseline_policies" },
  configuration: { tab: "setup", subComponent: "baseline_policies" },
  groups: { tab: "setup", subComponent: "required_groups" },
};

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
  const [params, setParams] = useSearchParams();

  const load = useCallback(async () => {
    try {
      // The member-readable module list: a governance delegate cannot read the administrator's sub-component list.
      const [loaded, modules] = await Promise.all([
        profileApi.get(orgId, profileId),
        api.get<OrgEnabledModule[]>(`/api/v1/orgs/${orgId}/enabled-modules`),
      ]);
      setProfile(loaded);
      const off = new Set(modules.find((m) => m.module_key === "traceability")?.disabled_sub_components);
      setEnabled(new Set(Object.values(PARTS).map((part) => part.subComponent).filter((key) => !off.has(key))));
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
  const parts = new Set((Object.keys(PARTS) as ProfilePartTab[]).filter((part) => enabled.has(PARTS[part].subComponent)));
  const offered = new Set<TabKey>(["overview", ...[...parts].map((part) => PARTS[part].tab)]);
  const tabs: TabDef<TabKey>[] = TABS.filter((tab) => offered.has(tab.key));
  const named = tabParam !== "" ? tabParam : PART_ADDRESSES[params.get("tab") ?? ""];
  const active: TabKey = named !== undefined && offered.has(named) ? named : "overview";

  /** Opens a section, asking it to open its create dialog where `add` is given. */
  const openPart = (tab: ProfilePartTab, add?: string) => setParams((current) => {
    const next = new URLSearchParams(current);
    next.set("tab", PARTS[tab].tab);
    if (add) next.set(ADD_PARAM, add);
    return next;
  });
  /** Changes section; the Overview reads the profile again so its counts include what the other sections added. */
  const changeTab = (tab: TabKey) => {
    setTab(tab);
    if (tab === "overview") void load();
  };

  return (
    <div className="stack">
      <RecordHeader
        headingLevel="h2" recordLabel="Profile" title={profile.name}
        badges={<Badge tone={PROFILE_MODE_TONE[profile.mode]}>{PROFILE_MODE_LABEL[profile.mode]}</Badge>}
        subtitle={profile.description || undefined}
        titleAddon={<EntitySwitcher label="Switch profile" currentId={profile.id} loadOptions={loadProfileOptions} reloadKey={profile.name} />}
        back={{ onClick: onBack, label: listLabel }}
      />
      <Tabs idPrefix={idPrefix} tabs={tabs} active={active} onChange={changeTab} />
      <PolicyExportScopeProvider ownerProjectId={ownerProjectId}>
        <div {...tabPanelProps(idPrefix, active)} className="stack">
          {active === "overview" && (
            <>
              <ProfileSetsList contributions={profile.contributions} offered={parts} onOpen={openPart} />
              <ProfileOverviewTab orgId={orgId} profile={profile} onChange={setProfile} />
            </>
          )}
          {active === "rules" && (
            <HeadedSection title="Traceability rules" help={TAB_HELP.rules}><ProfileRulesTab orgId={orgId} profileId={profileId} /></HeadedSection>
          )}
          {active === "matrices" && (
            <HeadedSection title="Traceability matrices" help={TAB_HELP.matrices}><ProfileMatricesTab orgId={orgId} profileId={profileId} /></HeadedSection>
          )}
          {active === "approval" && (
            <HeadedSection title="Approval policy" help={TAB_HELP.approval}><ProfileApprovalTab orgId={orgId} profileId={profileId} /></HeadedSection>
          )}
          {active === "lifecycle_review" && (
            <>
              {parts.has("lifecycle") && (
                <HeadedSection title="Lifecycle" help={TAB_HELP.lifecycle}><ProfileLifecycleTab orgId={orgId} profileId={profileId} /></HeadedSection>
              )}
              {parts.has("review") && (
                <HeadedSection title="Review schedules" help={TAB_HELP.review}><ProfileReviewTab orgId={orgId} profileId={profileId} /></HeadedSection>
              )}
              {parts.has("link_review") && (
                <HeadedSection title="Link review" help={TAB_HELP.linkReview}><ProfileLinkReviewTab orgId={orgId} profileId={profileId} /></HeadedSection>
              )}
            </>
          )}
          {active === "baseline" && <ProfileBaselineTab orgId={orgId} profileId={profileId} />}
          {active === "setup" && (
            <>
              {parts.has("configuration") && <ProfileConfigurationTab orgId={orgId} profileId={profileId} />}
              {parts.has("groups") && <ProfileRequiredGroupsTab orgId={orgId} profileId={profileId} onChanged={() => void load()} />}
            </>
          )}
        </div>
      </PolicyExportScopeProvider>
    </div>
  );
}
