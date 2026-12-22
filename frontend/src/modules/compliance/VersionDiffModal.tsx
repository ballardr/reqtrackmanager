/**
 * Module: modules/compliance/VersionDiffModal
 *
 * §27's version-diff viewer: fetches `GET .../diff/{other}` for two versions of one standard and renders its five categories
 * (added, removed, modified, replaced, re-mapped) through `VersionDiffView`. Read-only: migrating a project to a version is
 * project-scoped and is `MigrateVersionModal`.
 */
import { useEffect, useState } from "react";

import { Modal } from "../../components/Modal";
import { toErrorMessage } from "../../context/ToastContext";
import * as complianceApi from "./api";
import type { ComplianceStandardVersion, StandardVersionDiff } from "./types";
import { VersionDiffView } from "./VersionDiffView";
import { LabeledSelect } from "../../components/LabeledSelect";
import { useResetOnChange } from "../../hooks/useResetOnChange";

interface Props {
  orgId: string;
  standardId: string;
  fromVersionId: string;
  versions: ComplianceStandardVersion[];
  onClose: () => void;
}

export function VersionDiffModal({ orgId, standardId, fromVersionId, versions, onClose }: Props) {
  const otherVersions = versions.filter((v) => v.id !== fromVersionId);
  const [otherVersionId, setOtherVersionId] = useState(otherVersions[0]?.id ?? "");
  const [diff, setDiff] = useState<StandardVersionDiff | null>(null);
  const [error, setError] = useState<string | null>(null);

  useResetOnChange([orgId, standardId, fromVersionId, otherVersionId], () => {
    setDiff(null);
    setError(null);
  });

  useEffect(() => {
    if (!otherVersionId) return;
    complianceApi
      .getStandardVersionDiff(orgId, standardId, fromVersionId, otherVersionId)
      .then(setDiff)
      .catch((err) => setError(toErrorMessage(err, "Could not compute diff.")));
  }, [orgId, standardId, fromVersionId, otherVersionId]);

  function labelFor(versionId: string): string {
    return versions.find((v) => v.id === versionId)?.version_label ?? versionId;
  }

  return (
    <Modal title="Compare versions" onClose={onClose} size="lg">
      <div className="stack">
        <LabeledSelect helpNotNeeded
          label="Compare with"
          ariaLabel="Compare with version"
          value={otherVersionId}
          onChange={setOtherVersionId}
          options={otherVersions.map((v) => ({ value: v.id, label: v.version_label }))}
          placeholder="Select a version…"
        />

        {error && <div style={{ color: "var(--color-danger)" }}>{error}</div>}

        {diff && <VersionDiffView diff={diff} versionLabel={labelFor} />}

        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button className="btn" onClick={onClose}>Close</button>
        </div>
      </div>
    </Modal>
  );
}
