/**
 * Module: modules/traceability/ProfileConfigurationTab
 *
 * The Configuration tab of a governance profile: the modules, type names, configuration checks and project settings the profile requires
 * of the projects it applies to, each with a level and, for a module or a setting, what is done beyond reporting.
 *
 * Responsibilities: read the profile's rows and edit them as one settings group with one Save (`SettingsForm`); offer Apply
 * now (after the rows are saved) to apply to the projects again the requirements that turn a module on or set a value.
 *
 * Dependencies: `profileApi`, `ConfigurationSettingsFields`.
 */
import { useCallback, useState } from "react";

import { ConfirmDialog } from "../../components/ConfirmDialog";
import { HeadedSection } from "../../components/HeadedSection";
import { LoadFailed } from "../../components/LoadFailed";
import { SettingsForm } from "../../components/SettingsForm";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useAddRequest } from "../../hooks/useAddRequest";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { profileApi } from "./api";
import { ConfigurationSettingsFields } from "./ConfigurationSettingsFields";
import { applySummary, sameConfiguration } from "./policyText";
import type { ConfigurationRequirement, ProfileConfiguration } from "./types";
import { POLICY_KIND, useProfileKindExport } from "./policyExport";

/**
 * @param orgId The organisation that owns the profile.
 * @param profileId The profile whose configuration requirements are edited.
 */
export function ProfileConfigurationTab({ orgId, profileId }: { orgId: string; profileId: string }) {
  const exportItems = useProfileKindExport(orgId, profileId, [POLICY_KIND.configuration], "configuration requirements");
  const [data, setData] = useState<ProfileConfiguration | null>(null);
  const [draft, setDraft] = useState<ConfigurationRequirement[]>([]);
  const [failure, setFailure] = useState<string | null>(null);
  const [confirmApply, setConfirmApply] = useState(false);
  const { showToast } = useToast();
  const addRequest = useAddRequest();

  const load = useCallback(async () => {
    try {
      const loaded = await profileApi.configuration(orgId, profileId);
      setData(loaded);
      setDraft(loaded.rows);
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "The configuration requirements could not be loaded."));
    }
  }, [orgId, profileId]);
  useLoadOnChange(load, [orgId, profileId]);

  async function save() {
    const next = await profileApi.setConfiguration(orgId, profileId, draft);
    setData(next);
    setDraft(next.rows);
  }

  async function applyNow() {
    setConfirmApply(false);
    try {
      showToast(applySummary(await profileApi.applyConfiguration(orgId, profileId)));
    } catch (err) {
      showToast(toErrorMessage(err, "The configuration requirements could not be applied."), "error");
    }
  }

  if (failure && !data) return <LoadFailed message={failure} onRetry={() => void load()} />;
  if (!data) return <Spinner />;
  const dirty = !sameConfiguration(draft, data.rows);
  const writes = data.rows.some((row) => row.enforcement !== "check");
  return (
    <>
      <HeadedSection title="Configuration requirements">
        <SettingsForm dirty={dirty} onSave={save} successMessage="Configuration requirements saved.">
          <ConfigurationSettingsFields
            rows={draft} onChange={setDraft} modules={data.modules} checks={data.checks} settings={data.settings} types={data.types}
            demands={data.rule_demands} ownedByProfile
            addRequest={addRequest === "module" || addRequest === "type" || addRequest === "setting" || addRequest === "check" ? addRequest : undefined}
            extraActions={[...exportItems, ...(!dirty && writes ? [{ label: "Apply now", onSelect: () => setConfirmApply(true) }] : [])]}
          />
        </SettingsForm>
      </HeadedSection>
      {confirmApply && (
        <ConfirmDialog
          title="Apply configuration requirements" confirmLabel="Apply now" onConfirm={() => void applyNow()} onCancel={() => setConfirmApply(false)}
          message="Every requirement of this profile that turns a module on, adds a type name or sets a value is applied again to the projects it reaches, replacing a value a project has changed since it was applied."
        />
      )}
    </>
  );
}
