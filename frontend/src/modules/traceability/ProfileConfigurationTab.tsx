/**
 * Module: modules/traceability/ProfileConfigurationTab
 *
 * The Configuration tab of a governance profile: the modules and configuration checks the profile requires of the projects it
 * applies to, each with a level.
 *
 * Responsibilities: read the profile's rows and edit them as one settings group with one Save (`SettingsForm`).
 *
 * Dependencies: `profileApi`, `ConfigurationSettingsFields`.
 */
import { useCallback, useState } from "react";

import { LoadFailed } from "../../components/LoadFailed";
import { SettingsForm } from "../../components/SettingsForm";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { profileApi } from "./api";
import { ConfigurationSettingsFields } from "./ConfigurationSettingsFields";
import { sameConfiguration } from "./policyText";
import type { ConfigurationRequirement, ProfileConfiguration } from "./types";

/**
 * @param orgId The organisation that owns the profile.
 * @param profileId The profile whose configuration requirements are edited.
 */
export function ProfileConfigurationTab({ orgId, profileId }: { orgId: string; profileId: string }) {
  const [data, setData] = useState<ProfileConfiguration | null>(null);
  const [draft, setDraft] = useState<ConfigurationRequirement[]>([]);
  const [failure, setFailure] = useState<string | null>(null);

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

  if (failure && !data) return <LoadFailed message={failure} onRetry={() => void load()} />;
  if (!data) return <Spinner />;
  return (
    <SettingsForm dirty={!sameConfiguration(draft, data.rows)} onSave={save} successMessage="Configuration requirements saved.">
      <ConfigurationSettingsFields rows={draft} onChange={setDraft} modules={data.modules} checks={data.checks} />
    </SettingsForm>
  );
}
