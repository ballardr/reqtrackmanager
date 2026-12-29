/**
 * Module: components/OrgLimitsPanel
 *
 * The Limits page of an organisation's server administration: its file upload switch and storage limit, and how many
 * large operations it may run at once, each with its use.
 *
 * Responsibilities:
 * - Read `GET /orgs/{id}/storage` and `GET /orgs/{id}/work-limit` and show the values beside what they are measured against.
 * - Save each group with its own Save, since each is one request of its own.
 * - Show the same figures read-only when the server says the caller cannot change them (`can_edit`).
 *
 * Design decisions: an empty limit means "follow the server default" and the placeholder says what that is, so "no limit"
 * against a default is a checkbox of its own; a storage limit is entered in MB or GB and stored in bytes
 * (`utils/storageLimit`); usage uses the shared `ProgressMeter`.
 * External dependencies: `api`, `CollapsibleSection`, `SettingsForm`, `StorageLimitField`, `WorkLimitField`.
 */
import { type ReactNode, useState } from "react";

import { api } from "../api/client";
import type { OrgStorage, OrgWorkLimit } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { formatFileSize } from "../utils/formatFileSize";
import { joinStorageLimit, splitStorageLimit, type StorageUnit } from "../utils/storageLimit";
import { parseWorkLimit } from "../utils/workLimit";

import { CollapsibleSection } from "./CollapsibleSection";
import { CheckboxField, ToggleField } from "./FormFields";
import { ProgressMeter } from "./ProgressMeter";
import { SettingsForm } from "./SettingsForm";
import { Spinner } from "./Spinner";
import { StorageLimitField } from "./StorageLimitField";
import { WorkLimitField } from "./WorkLimitField";

/** One figure of the organisation's use, as a caption and a value. */
function Figure({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="row" style={{ gap: "var(--space-2)" }}>
      <span>{label}</span>
      <span>{children}</span>
    </div>
  );
}

/** The edited values of the storage group, as its fields hold them. */
interface StorageDraft { enabled: boolean; amount: string; unit: StorageUnit; unlimited: boolean }

/** The fields' values for the stored rules. */
function storageDraft(storage: OrgStorage): StorageDraft {
  const { amount, unit } = splitStorageLimit(storage.storage_quota_bytes);
  return { enabled: storage.file_uploads_enabled, amount, unit, unlimited: storage.storage_quota_unlimited };
}

/**
 * The upload switch and storage limit.
 *
 * @param orgId The organisation.
 * @param loaded The stored rules and use.
 */
function StorageLimits({ orgId, loaded }: { orgId: string; loaded: OrgStorage }) {
  const strings = useStrings();
  const [storage, setStorage] = useState(loaded);
  const [draft, setDraft] = useState(() => storageDraft(loaded));
  const change = (part: Partial<StorageDraft>) => setDraft((current) => ({ ...current, ...part }));
  const saved = storageDraft(storage);
  const dirty = (Object.keys(saved) as (keyof StorageDraft)[]).some((key) => draft[key] !== saved[key]);
  const canEdit = storage.can_edit;
  const limit = storage.effective_quota_bytes;
  const placeholder = storage.default_storage_quota_bytes === null
    ? strings.orgStorage.placeholderNone
    : strings.orgStorage.placeholderDefault(formatFileSize(storage.default_storage_quota_bytes));

  async function save() {
    const bytes = draft.unlimited ? null : joinStorageLimit(draft.amount, draft.unit);
    if (bytes === undefined) throw new Error(strings.orgStorage.invalidLimit);
    const next = await api.put<OrgStorage>(`/api/v1/orgs/${orgId}/storage`, {
      file_uploads_enabled: draft.enabled, storage_quota_bytes: bytes, storage_quota_unlimited: draft.unlimited,
    });
    setStorage(next);
    setDraft(storageDraft(next));
  }

  return (
    <SettingsForm dirty={dirty} onSave={save} successMessage={strings.orgStorage.saved} saveName={strings.orgStorage.saveStorage} readOnly={!canEdit}>
      {!storage.deployment_uploads_enabled && <p role="status">{strings.orgStorage.deploymentOff}</p>}
      <ToggleField
        label={strings.orgStorage.uploadsEnabled} checked={draft.enabled} onChange={(enabled) => change({ enabled })}
        unavailableReason={canEdit ? null : strings.orgStorage.readOnly}
        help={strings.help.orgUploadsEnabled}
      />
      <StorageLimitField
        label={strings.orgStorage.limit} amount={draft.unlimited ? "" : draft.amount} unit={draft.unit}
        onAmountChange={(amount) => change({ amount })} onUnitChange={(unit) => change({ unit })}
        placeholder={draft.unlimited ? strings.orgStorage.placeholderNone : placeholder} disabled={!canEdit || draft.unlimited}
        help={strings.help.orgStorageLimit}
      />
      <CheckboxField
        label={strings.orgStorage.unlimited} checked={draft.unlimited} onChange={(unlimited) => change({ unlimited })} disabled={!canEdit}
        help={strings.help.orgStorageUnlimited}
      />
      <div className="stack" style={{ gap: "var(--space-1)" }}>
        <span>{strings.orgStorage.used}</span>
        {limit === null
          ? <span>{strings.orgStorage.usedNoLimit(formatFileSize(storage.used_bytes))}</span>
          : <ProgressMeter
              value={storage.used_bytes} max={limit}
              label={strings.orgStorage.usedOfLimit(formatFileSize(storage.used_bytes), formatFileSize(limit), limit > 0 ? Math.round((storage.used_bytes / limit) * 100) : 100)}
            />}
      </div>
      <Figure label={strings.orgStorage.files}>{storage.file_count.toLocaleString()}</Figure>
    </SettingsForm>
  );
}

/** The limit's text as its field holds it. */
const workText = (work: OrgWorkLimit) => (work.work_limit === null ? "" : String(work.work_limit));

/**
 * The limit on large operations.
 *
 * @param orgId The organisation.
 * @param loaded The stored limit and use.
 */
function WorkLimits({ orgId, loaded }: { orgId: string; loaded: OrgWorkLimit }) {
  const strings = useStrings();
  const [work, setWork] = useState(loaded);
  const [limit, setLimit] = useState(() => workText(loaded));
  const [unlimited, setUnlimited] = useState(loaded.work_limit_unlimited);
  const canEdit = work.can_edit;

  async function save() {
    const operations = unlimited ? null : parseWorkLimit(limit);
    if (operations === undefined) throw new Error(strings.workLimit.invalid);
    const next = await api.put<OrgWorkLimit>(`/api/v1/orgs/${orgId}/work-limit`, { work_limit: operations, work_limit_unlimited: unlimited });
    setWork(next);
    setLimit(workText(next));
    setUnlimited(next.work_limit_unlimited);
  }

  return (
    <SettingsForm
      dirty={limit !== workText(work) || unlimited !== work.work_limit_unlimited} onSave={save} readOnly={!canEdit}
      successMessage={strings.orgStorage.saved} saveName={strings.workLimit.save}
    >
      <WorkLimitField
        label={strings.workLimit.limit} value={unlimited ? "" : limit} onChange={setLimit} disabled={!canEdit || unlimited}
        placeholder={unlimited || work.default_work_limit === null
          ? strings.workLimit.placeholderNone : strings.workLimit.placeholderDefault(work.default_work_limit)}
        help={strings.help.orgWorkLimit}
      />
      <CheckboxField
        label={strings.workLimit.unlimited} checked={unlimited} onChange={setUnlimited} disabled={!canEdit}
        help={strings.help.orgWorkUnlimited}
      />
      <Figure label={strings.workLimit.running}>{work.running.toLocaleString()}</Figure>
      <Figure label={strings.workLimit.waiting}>{work.waiting.toLocaleString()}</Figure>
      <Figure label={strings.workLimit.refused}>{work.refused_last_day.toLocaleString()}</Figure>
    </SettingsForm>
  );
}

/**
 * @param orgId The organisation whose limits are shown.
 * @returns The two groups, a spinner while they load, or a message when the read failed.
 */
export function OrgLimitsPanel({ orgId }: { orgId: string }) {
  const strings = useStrings();
  const [limits, setLimits] = useState<{ storage: OrgStorage; work: OrgWorkLimit } | "failed" | null>(null);

  useLoadOnChange(async () => {
    setLimits(null);
    try {
      const [storage, work] = await Promise.all([
        api.get<OrgStorage>(`/api/v1/orgs/${orgId}/storage`), api.get<OrgWorkLimit>(`/api/v1/orgs/${orgId}/work-limit`),
      ]);
      setLimits({ storage, work });
    } catch {
      setLimits("failed");
    }
  }, [orgId]);

  if (limits === "failed") return <p role="alert">{strings.orgStorage.loadError}</p>;
  if (!limits) return <Spinner />;
  return (
    <div className="stack">
      <CollapsibleSection sectionKey="orgAdmin.limits.storage" title={strings.orgStorage.storageSection} collapsible={false}>
        <StorageLimits orgId={orgId} loaded={limits.storage} />
      </CollapsibleSection>
      <CollapsibleSection sectionKey="orgAdmin.limits.work" title={strings.workLimit.section} collapsible={false}>
        <WorkLimits orgId={orgId} loaded={limits.work} />
      </CollapsibleSection>
      {!limits.storage.can_edit && <p className="text-muted">{strings.orgStorage.readOnly}</p>}
    </div>
  );
}
