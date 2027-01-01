/**
 * Module: modules/decisions/comparisons/ComparisonSettingsPanel
 *
 * The options comparison settings of a project and of an organisation: whether a concluded comparison counts as approved, who
 * moderates independent scores, and whether the Decision roles also apply to comparisons.
 *
 * Responsibilities:
 * - Project: each value in effect with where it comes from, a way back to the inherited value, and the lock of a governance
 *   profile. One Save stores what changed.
 * - Organisation: the values its projects start from.
 *
 * Design decisions:
 * - The linked roles are a card of their own and are stored at once, because they are another setting of another endpoint and a
 *   single switch.
 * - Returning to the inherited value shows that value before it is saved, so a person sees what they are choosing.
 *
 * External dependencies: `SettingsForm`, `OverridePill`, `SettingLockNote`, `ModuleRoleLinkSettings`.
 */
import { useState } from "react";

import { CollapsibleSection } from "../../../components/CollapsibleSection";
import { CheckboxField } from "../../../components/FormFields";
import { LabeledSelect } from "../../../components/LabeledSelect";
import { LoadFailed } from "../../../components/LoadFailed";
import { ModuleRoleLinkSettings } from "../../../components/ModuleRoleLinkSettings";
import { OverridePill } from "../../../components/OverridePill";
import { SettingLockNote } from "../../../components/SettingLockNote";
import { SettingsForm } from "../../../components/SettingsForm";
import { Spinner } from "../../../components/Spinner";
import { toErrorMessage } from "../../../context/ToastContext";
import { useConfigurationLocks } from "../../../hooks/useConfigurationLocks";
import { useLoadOnChange } from "../../../hooks/useLoadOnChange";
import { labelOptions } from "../../../utils/labelOptions";
import { getComparisonSettings, getOrgComparisonSettings, setComparisonSettings, setOrgComparisonSettings } from "./api";
import { COMPARISONS_HELP } from "./help";
import { MODERATION_BY_LABEL, SETTING_SOURCE_LABEL } from "./types";
import type { ComparisonSettings, ModerationBy, OrgComparisonSettings, SettingSource } from "./types";

const TITLE = "Options comparison settings";
const SAVED = "Options comparison settings saved.";
const SAVE_NAME = "Save options comparison settings";
const LOAD_FAILED = "Could not load the options comparison settings.";

/** The two controls, drawn alike at both levels. */
function CountsField({ value, disabled, onChange }: { value: boolean; disabled?: boolean; onChange: (value: boolean) => void }) {
  return (
    <CheckboxField
      help={COMPARISONS_HELP.concludedCounts} label="A concluded comparison counts as approved" checked={value} disabled={disabled}
      onChange={onChange}
    />
  );
}

function ModerationField({ value, disabled, onChange }: { value: ModerationBy; disabled?: boolean; onChange: (value: ModerationBy) => void }) {
  return (
    <LabeledSelect
      fixedWidth="20rem" help={COMPARISONS_HELP.moderationBy} label="Who can moderate independent scores" value={value} placeholder={null}
      disabled={disabled} onChange={(next) => onChange(next as ModerationBy)} options={labelOptions(MODERATION_BY_LABEL)}
    />
  );
}

/** Where a project's value comes from, and the way back to the inherited one. */
function Origin({ own, inheritedFrom, locked, onReset }: {
  own: boolean; inheritedFrom: SettingSource; locked: boolean; onReset: () => void;
}) {
  return (
    <div className="row">
      <OverridePill
        custom={own} onReset={locked ? undefined : onReset} resetLabel="Use inherited value" defaultLabel={SETTING_SOURCE_LABEL[inheritedFrom]}
      />
    </div>
  );
}

/** @param projectId The project whose settings these are. */
export function ProjectComparisonSettingsPanel({ projectId }: { projectId: string }) {
  const { lockOf } = useConfigurationLocks(projectId);
  const [stored, setStored] = useState<ComparisonSettings | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  /** The unsaved choices; `undefined` while a setting is as stored and null to follow the inherited value. */
  const [counts, setCounts] = useState<boolean | null | undefined>(undefined);
  const [moderation, setModeration] = useState<ModerationBy | null | undefined>(undefined);

  const load = async () => {
    try {
      setStored(await getComparisonSettings(projectId));
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, LOAD_FAILED));
    }
  };
  useLoadOnChange(load, [projectId]);

  if (failure) return <LoadFailed message={failure} onRetry={() => { setFailure(null); void load(); }} />;
  if (!stored) return <Spinner />;

  const ownCounts = counts === undefined ? stored.own_concluded_counts_as_approved : counts;
  const ownModeration = moderation === undefined ? stored.own_moderation_by : moderation;
  const countsChanged = ownCounts !== stored.own_concluded_counts_as_approved;
  const moderationChanged = ownModeration !== stored.own_moderation_by;
  const countsLock = lockOf("decisions:comparisons_counted_as_approved");
  const moderationLock = lockOf("decisions:comparison_moderation_by");

  return (
    <div className="stack">
      <CollapsibleSection sectionKey="decisions.comparisonSettings" title={TITLE} collapsible={false}>
        <SettingsForm
          dirty={countsChanged || moderationChanged} successMessage={SAVED} saveName={SAVE_NAME}
          onSave={async () => {
            setStored(await setComparisonSettings(projectId, {
              ...(countsChanged ? { concluded_counts_as_approved: ownCounts } : {}),
              ...(moderationChanged ? { moderation_by: ownModeration } : {}),
            }));
            setCounts(undefined);
            setModeration(undefined);
          }}
        >
          <div className="stack" style={{ gap: "var(--space-2)" }}>
            <Origin
              own={ownCounts !== null} inheritedFrom={stored.inherited_concluded_counts_as_approved_source} locked={countsLock !== undefined}
              onReset={() => setCounts(null)}
            />
            <CountsField
              value={ownCounts ?? stored.inherited_concluded_counts_as_approved} disabled={countsLock !== undefined} onChange={setCounts}
            />
            <SettingLockNote lock={countsLock} />
          </div>
          <div className="stack" style={{ gap: "var(--space-2)" }}>
            <Origin
              own={ownModeration !== null} inheritedFrom={stored.inherited_moderation_by_source} locked={moderationLock !== undefined}
              onReset={() => setModeration(null)}
            />
            <ModerationField
              value={ownModeration ?? stored.inherited_moderation_by} disabled={moderationLock !== undefined} onChange={setModeration}
            />
            <SettingLockNote lock={moderationLock} />
          </div>
        </SettingsForm>
      </CollapsibleSection>
      <ModuleRoleLinkSettings scope={{ projectId }} moduleKey="decisions" sectionKey="decisions.roleLinks" />
    </div>
  );
}

/** @param orgId The organisation whose settings these are. */
export function OrgComparisonSettingsPanel({ orgId }: { orgId: string }) {
  const [stored, setStored] = useState<OrgComparisonSettings | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [counts, setCounts] = useState<boolean | null>(null);
  const [moderation, setModeration] = useState<ModerationBy | null>(null);

  const load = async () => {
    try {
      setStored(await getOrgComparisonSettings(orgId));
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, LOAD_FAILED));
    }
  };
  useLoadOnChange(load, [orgId]);

  if (failure) return <LoadFailed message={failure} onRetry={() => { setFailure(null); void load(); }} />;
  if (!stored) return <Spinner />;

  const shownCounts = counts ?? stored.concluded_counts_as_approved;
  const shownModeration = moderation ?? stored.moderation_by;
  const countsChanged = shownCounts !== stored.concluded_counts_as_approved;
  const moderationChanged = shownModeration !== stored.moderation_by;

  return (
    <div className="stack">
      <CollapsibleSection sectionKey="decisions.orgComparisonSettings" title={TITLE} help={COMPARISONS_HELP.settingsOrganization} collapsible={false}>
        <SettingsForm
          dirty={countsChanged || moderationChanged} successMessage={SAVED} saveName={SAVE_NAME}
          onSave={async () => {
            setStored(await setOrgComparisonSettings(orgId, {
              ...(countsChanged ? { concluded_counts_as_approved: shownCounts } : {}),
              ...(moderationChanged ? { moderation_by: shownModeration } : {}),
            }));
            setCounts(null);
            setModeration(null);
          }}
        >
          <CountsField value={shownCounts} onChange={setCounts} />
          <ModerationField value={shownModeration} onChange={setModeration} />
        </SettingsForm>
      </CollapsibleSection>
      <ModuleRoleLinkSettings scope={{ organizationId: orgId }} moduleKey="decisions" sectionKey="decisions.orgRoleLinks" />
    </div>
  );
}
