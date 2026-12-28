/**
 * Module: components/OrgLimitsDialog
 *
 * The dialog in which a server administrator or Platform subscription manager sets an organisation's limits: its file
 * upload switch and storage limit, and how many large operations it may run at once, each with its use.
 *
 * Responsibilities:
 * - Read `GET /orgs/{id}/storage` and `GET /orgs/{id}/work-limit` and show the values beside what they are measured against.
 * - Save from the form header, sending only the part that changed, and say so with a toast.
 * - Show the same figures read-only when the server says the caller cannot change them (`can_edit`).
 *
 * Design decisions: an empty limit means "follow the server default" and the placeholder says what that is, so "no limit"
 * against a default is a checkbox of its own; a storage limit is entered in MB or GB and stored in bytes
 * (`utils/storageLimit`); usage uses the shared `ProgressMeter`.
 * External dependencies: `api`, `Modal`, `FormActions`, `HeadedSection`, `StorageLimitField`, `WorkLimitField`.
 */
import { type ReactNode, useState } from "react";

import { api } from "../api/client";
import type { OrgStorage, OrgWorkLimit } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { formatFileSize } from "../utils/formatFileSize";
import { joinStorageLimit, splitStorageLimit, type StorageUnit } from "../utils/storageLimit";
import { parseWorkLimit } from "../utils/workLimit";

import { FormActions } from "./FormActions";
import { CheckboxField, ToggleField } from "./FormFields";
import { HeadedSection } from "./HeadedSection";
import { Modal } from "./Modal";
import { ProgressMeter } from "./ProgressMeter";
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

/**
 * @param orgId The organisation.
 * @param orgName The organisation's name, for the title.
 * @param onClose Closes the dialog.
 * @param onSaved Called after a successful save, so the caller can refresh anything that shows the rules.
 */
export function OrgLimitsDialog({
  orgId, orgName, onClose, onSaved,
}: { orgId: string; orgName: string; onClose: () => void; onSaved?: () => void }) {
  const strings = useStrings();
  const { showToast } = useToast();
  const [storage, setStorage] = useState<OrgStorage | null>(null);
  const [work, setWork] = useState<OrgWorkLimit | null>(null);
  const [workLimit, setWorkLimit] = useState("");
  const [workUnlimited, setWorkUnlimited] = useState(false);
  const [storageUnlimited, setStorageUnlimited] = useState(false);
  const [enabled, setEnabled] = useState(true);
  const [amount, setAmount] = useState("");
  const [unit, setUnit] = useState<StorageUnit>("GB");
  const [error, setError] = useState<string | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);

  useLoadOnChange(async () => {
    try {
      const [loaded, loadedWork] = await Promise.all([
        api.get<OrgStorage>(`/api/v1/orgs/${orgId}/storage`), api.get<OrgWorkLimit>(`/api/v1/orgs/${orgId}/work-limit`),
      ]);
      const parts = splitStorageLimit(loaded.storage_quota_bytes);
      setStorage(loaded);
      setEnabled(loaded.file_uploads_enabled);
      setAmount(parts.amount);
      setUnit(parts.unit);
      setStorageUnlimited(loaded.storage_quota_unlimited);
      setWork(loadedWork);
      setWorkLimit(loadedWork.work_limit === null ? "" : String(loadedWork.work_limit));
      setWorkUnlimited(loadedWork.work_limit_unlimited);
    } catch {
      setLoadFailed(true);
    }
  }, [orgId]);

  async function save() {
    if (!storage || !work) return;
    const limit = storageUnlimited ? null : joinStorageLimit(amount, unit);
    const operations = workUnlimited ? null : parseWorkLimit(workLimit);
    if (limit === undefined || operations === undefined) {
      setError(limit === undefined ? strings.orgStorage.invalidLimit : strings.workLimit.invalid);
      return;
    }
    setError(null);
    try {
      if (enabled !== storage.file_uploads_enabled || limit !== storage.storage_quota_bytes || storageUnlimited !== storage.storage_quota_unlimited) {
        setStorage(await api.put<OrgStorage>(`/api/v1/orgs/${orgId}/storage`, {
          file_uploads_enabled: enabled, storage_quota_bytes: limit, storage_quota_unlimited: storageUnlimited,
        }));
      }
      if (operations !== work.work_limit || workUnlimited !== work.work_limit_unlimited) {
        await api.put<OrgWorkLimit>(`/api/v1/orgs/${orgId}/work-limit`, { work_limit: operations, work_limit_unlimited: workUnlimited });
      }
      showToast(strings.orgStorage.saved);
      onSaved?.();
      onClose();
    } catch (err) {
      setError(toErrorMessage(err, strings.common.error));
    }
  }

  const body = (() => {
    if (loadFailed) return <p role="alert">{strings.orgStorage.loadError}</p>;
    if (!storage || !work) return <Spinner />;
    const canEdit = storage.can_edit;
    const placeholder = storage.default_storage_quota_bytes === null
      ? strings.orgStorage.placeholderNone
      : strings.orgStorage.placeholderDefault(formatFileSize(storage.default_storage_quota_bytes));
    const limit = storage.effective_quota_bytes;
    return (
      <div className="stack">
        <HeadedSection title={strings.orgStorage.storageSection}>
          {!storage.deployment_uploads_enabled && <p role="status">{strings.orgStorage.deploymentOff}</p>}
          <ToggleField
            label={strings.orgStorage.uploadsEnabled} checked={enabled} onChange={setEnabled} disabled={!canEdit}
            help={strings.help.orgUploadsEnabled}
          />
          <StorageLimitField
            label={strings.orgStorage.limit} amount={storageUnlimited ? "" : amount} unit={unit} onAmountChange={setAmount} onUnitChange={setUnit}
            placeholder={storageUnlimited ? strings.orgStorage.placeholderNone : placeholder} disabled={!canEdit || storageUnlimited}
            help={strings.help.orgStorageLimit}
          />
          <CheckboxField
            label={strings.orgStorage.unlimited} checked={storageUnlimited} onChange={setStorageUnlimited} disabled={!canEdit}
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
        </HeadedSection>
        <HeadedSection title={strings.workLimit.section}>
          <WorkLimitField
            label={strings.workLimit.limit} value={workUnlimited ? "" : workLimit} onChange={setWorkLimit} disabled={!canEdit || workUnlimited}
            placeholder={workUnlimited || work.default_work_limit === null
              ? strings.workLimit.placeholderNone : strings.workLimit.placeholderDefault(work.default_work_limit)}
            help={strings.help.orgWorkLimit}
          />
          <CheckboxField
            label={strings.workLimit.unlimited} checked={workUnlimited} onChange={setWorkUnlimited} disabled={!canEdit}
            help={strings.help.orgWorkUnlimited}
          />
          <Figure label={strings.workLimit.running}>{work.running.toLocaleString()}</Figure>
          <Figure label={strings.workLimit.waiting}>{work.waiting.toLocaleString()}</Figure>
          <Figure label={strings.workLimit.refused}>{work.refused_last_day.toLocaleString()}</Figure>
        </HeadedSection>
        {!canEdit && <p className="text-muted">{strings.orgStorage.readOnly}</p>}
      </div>
    );
  })();

  return (
    <Modal title={strings.orgStorage.title(orgName)} onClose={onClose}>
      <FormActions error={error} onCancel={onClose} onSave={storage?.can_edit ? save : undefined} />
      {body}
    </Modal>
  );
}
