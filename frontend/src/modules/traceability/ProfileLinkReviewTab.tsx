/**
 * Module: modules/traceability/ProfileLinkReviewTab
 *
 * The Link review tab of a governance profile: what the profile makes of a link whose other record was withdrawn,
 * rejected, cancelled or archived, for each record type and link type.
 *
 * Responsibilities: read the profile's rows and edit them as one settings group with one Save (`SettingsForm`).
 *
 * Dependencies: `profileApi`, `LinkReviewSettingsFields`.
 */
import { useCallback, useState } from "react";

import { HeadingToolbar } from "../../components/headingActions";
import { LoadFailed } from "../../components/LoadFailed";
import { SettingsForm } from "../../components/SettingsForm";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { profileApi } from "./api";
import { LinkReviewSettingsFields } from "./LinkReviewSettingsFields";
import { sameLinkReview } from "./policyText";
import type { LinkReviewRule, ProfileLinkReview } from "./types";
import { ListMenuItems } from "../../components/ListActions";
import { POLICY_KIND, useProfileKindExport } from "./policyExport";

/**
 * @param orgId The organisation that owns the profile.
 * @param profileId The profile whose link review policy is edited.
 */
export function ProfileLinkReviewTab({ orgId, profileId }: { orgId: string; profileId: string }) {
  const exportItems = useProfileKindExport(orgId, profileId, [POLICY_KIND.linkReview], "link review policy");
  const [data, setData] = useState<ProfileLinkReview | null>(null);
  const [draft, setDraft] = useState<LinkReviewRule[]>([]);
  const [failure, setFailure] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const loaded = await profileApi.linkReview(orgId, profileId);
      setData(loaded);
      setDraft(loaded.rules);
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "The link review policy could not be loaded."));
    }
  }, [orgId, profileId]);
  useLoadOnChange(load, [orgId, profileId]);

  async function save() {
    const next = await profileApi.setLinkReview(orgId, profileId, draft);
    setData(next);
    setDraft(next.rules);
  }

  if (failure && !data) return <LoadFailed message={failure} onRetry={() => void load()} />;
  if (!data) return <Spinner />;
  return (
    <div className="stack">
      <HeadingToolbar><ListMenuItems items={exportItems} /></HeadingToolbar>
      <SettingsForm dirty={!sameLinkReview(draft, data.rules)} onSave={save} successMessage="Link review policy saved.">
      <LinkReviewSettingsFields nested rules={draft} onChange={setDraft} recordTypes={data.record_types} linkTypes={data.link_types} />
    </SettingsForm>
    </div>
  );
}
