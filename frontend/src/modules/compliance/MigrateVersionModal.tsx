/**
 * Module: modules/compliance/MigrateVersionModal
 *
 * §27's user-triggered version migration: a project adopts a newer published version of the standard an assignment tracks.
 *
 * Responsibilities:
 * - Offer the newer published versions of the standard, and preview the chosen one with the version diff
 *   (`VersionDiffView`) before anything changes, so the effect on assessments is read before it is applied.
 * - Let the person confirm, per replaced requirement whose mapping states equivalence, that its assessment is carried forward;
 *   the server rejects any other confirmation.
 * - Run the migration and report what was carried forward and what needs reassessment.
 *
 * Design decisions:
 * - The migration archives the current assignment and creates a new one, so a warning shows before it runs; the explanation of
 *   each choice is in the fields' help.
 *
 * Dependencies: `api` (versions, diff, migrate), `VersionDiffView`.
 */
import { useEffect, useState } from "react";

import { Modal } from "../../components/Modal";
import { FormActions } from "../../components/FormActions";
import { CheckboxField } from "../../components/FormFields";
import { InlineMessage } from "../../components/InlineMessage";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useResetOnChange } from "../../hooks/useResetOnChange";
import * as complianceApi from "./api";
import { COMPLIANCE_HELP } from "./help";
import { VersionDiffView } from "./VersionDiffView";
import type {
  ComplianceStandardVersion, ProjectCompliance, ProjectComplianceMigrationResult, StandardVersionDiff,
} from "./types";

/**
 * @param orgId The organisation that owns the standard.
 * @param projectId The project of the assignment.
 * @param standardId The standard the assignment tracks.
 * @param assignment The assignment to migrate.
 * @param onClose Closes the dialog without migrating.
 * @param onMigrated Called with the result once the migration has run; the caller opens the new assignment.
 */
export function MigrateVersionModal({
  orgId, projectId, standardId, assignment, onClose, onMigrated,
}: {
  orgId: string;
  projectId: string;
  standardId: string;
  assignment: ProjectCompliance;
  onClose: () => void;
  onMigrated: (result: ProjectComplianceMigrationResult) => void;
}) {
  const { showToast } = useToast();
  const [versions, setVersions] = useState<ComplianceStandardVersion[] | null>(null);
  const [chosenId, setChosenId] = useState("");
  const [diff, setDiff] = useState<StandardVersionDiff | null>(null);
  const [confirmed, setConfirmed] = useState<Set<string>>(new Set());
  const [migrating, setMigrating] = useState(false);

  useEffect(() => {
    complianceApi
      .listStandardVersions(orgId, standardId)
      .then(setVersions)
      .catch((err) => showToast(toErrorMessage(err, "Could not load the standard's versions."), "error"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId, standardId]);

  const current = versions?.find((v) => v.id === assignment.standard_version_id) ?? null;
  const targets = (versions ?? [])
    .filter((v) => v.status === "active" && current !== null && v.version_number > current.version_number)
    .sort((a, b) => b.version_number - a.version_number);

  // The newest published version unless the person chose another.
  const targetId = targets.some((v) => v.id === chosenId) ? chosenId : (targets[0]?.id ?? "");

  useResetOnChange([targetId], () => {
    setDiff(null);
    setConfirmed(new Set());
  });

  useEffect(() => {
    if (!targetId) return;
    let cancelled = false;
    complianceApi
      .getStandardVersionDiff(orgId, standardId, assignment.standard_version_id, targetId)
      .then((loaded) => { if (!cancelled) setDiff(loaded); })
      .catch((err) => showToast(toErrorMessage(err, "Could not compare the versions."), "error"));
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId, standardId, assignment.standard_version_id, targetId]);

  function labelFor(versionId: string): string {
    return versions?.find((v) => v.id === versionId)?.version_label ?? versionId;
  }

  function toggle(requirementId: string, on: boolean) {
    setConfirmed((prev) => {
      const next = new Set(prev);
      if (on) next.add(requirementId); else next.delete(requirementId);
      return next;
    });
  }

  async function migrate() {
    setMigrating(true);
    try {
      const result = await complianceApi.migrateProjectCompliance(projectId, assignment.id, {
        new_standard_version_id: targetId, confirmed_replacement_requirement_ids: [...confirmed],
      });
      showToast(`Migrated to ${labelFor(targetId)}. ${result.requires_reassessment_count} requirements need reassessment.`);
      onMigrated(result);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not migrate this assignment."), "error");
    } finally {
      setMigrating(false);
    }
  }

  return (
    <Modal title="Migrate to a newer version" onClose={onClose} size="lg" dirty={confirmed.size > 0}>
      <div className="stack">
        {versions === null ? (
          <Spinner />
        ) : targets.length === 0 ? (
          <p className="text-muted">There is no newer published version of this standard to migrate to.</p>
        ) : (
          <>
            <LabeledSelect
              help={COMPLIANCE_HELP.migrationTargetVersion} label="Migrate to" ariaLabel="Migrate to version" placeholder={null}
              value={targetId} onChange={setChosenId}
              options={targets.map((v) => ({ value: v.id, label: v.version_label }))}
            />
            <InlineMessage tone="warning">
              Migrating archives this assignment and starts a new one on the chosen version. Requirements that changed are reassessed.
            </InlineMessage>
            {diff === null ? (
              <Spinner />
            ) : (
              <VersionDiffView
                diff={diff}
                versionLabel={labelFor}
                replacedControl={(row) =>
                  row.implies_equivalence ? (
                    <CheckboxField
                      help={COMPLIANCE_HELP.migrationCarryForward}
                      label={`Carry forward the assessment of ${row.old_requirement.name}`}
                      checked={confirmed.has(row.new_requirement.id)}
                      onChange={(on) => toggle(row.new_requirement.id, on)}
                    />
                  ) : null}
              />
            )}
          </>
        )}
        <FormActions
          onCancel={onClose} onSave={() => void migrate()} saveLabel="Migrate"
          saveDisabled={migrating || diff === null || targets.length === 0}
        />
      </div>
    </Modal>
  );
}
