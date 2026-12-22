/**
 * Module: modules/compliance/AssignStandardModal
 *
 * The dialog that assigns a published compliance standard version to a project, shared by the project's Compliance
 * page (the project is known) and the organisation's By standard tab (a Compliance Manager chooses the project).
 *
 * Responsibilities:
 * - Load the organisation's standards and the published versions of the chosen one.
 * - Collect the standard, version and optional target compliance date, and the project when `projects` is given.
 * - Hand the values to the caller's `onSave`; the caller makes the request and closes the dialog.
 *
 * Dependencies: `modules/compliance/api`, the shared form fields and `FormActions`.
 */
import { useEffect, useState } from "react";

import { DateField } from "../../components/FormFields";
import { FormActions } from "../../components/FormActions";
import { FormGrid } from "../../components/FormGrid";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useResetOnChange } from "../../hooks/useResetOnChange";
import * as complianceApi from "./api";
import { COMPLIANCE_HELP } from "./help";
import type { ComplianceStandard, ComplianceStandardVersion } from "./types";

/** The values the dialog collects; `project_id` is present only when the dialog offered a project to choose. */
export interface AssignStandardValues {
  standard_id: string;
  standard_version_id: string;
  target_compliance_date: string | null;
  project_id?: string;
}

/**
 * @param orgId The organisation whose standards are offered.
 * @param projects When given, the projects a person may choose from (required before saving); omit when the project is fixed.
 * @param onCancel Closes the dialog without assigning.
 * @param onSave Called with the chosen values.
 */
export function AssignStandardModal({
  orgId,
  projects,
  onCancel,
  onSave,
}: {
  orgId: string;
  projects?: { id: string; name: string }[];
  onCancel: () => void;
  onSave: (values: AssignStandardValues) => void;
}) {
  const { showToast } = useToast();
  const [standards, setStandards] = useState<ComplianceStandard[] | null>(null);
  const [standardId, setStandardId] = useState("");
  const [versions, setVersions] = useState<ComplianceStandardVersion[] | null>(null);
  const [versionId, setVersionId] = useState("");
  const [targetDate, setTargetDate] = useState("");
  const [projectId, setProjectId] = useState("");

  useEffect(() => {
    complianceApi.listStandards(orgId).then(setStandards).catch((err) => {
      showToast(toErrorMessage(err, "Could not load compliance standards."), "error");
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId]);

  useResetOnChange([orgId, standardId], () => {
    setVersions(null);
    setVersionId("");
  });

  useEffect(() => {
    if (!standardId) return;
    complianceApi.listStandardVersions(orgId, standardId).then((all) => {
      const published = all.filter((v) => v.status === "active");
      setVersions(published);
      setVersionId(published[0]?.id ?? "");
    }).catch((err) => {
      showToast(toErrorMessage(err, "Could not load standard versions."), "error");
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId, standardId]);

  return (
    <Modal title="Assign compliance standard" onClose={onCancel} size="lg">
      <div className="stack">
        {standards === null ? (
          <Spinner />
        ) : standards.length === 0 ? (
          <p className="text-muted">No compliance standards exist in this organisation yet.</p>
        ) : (
          <FormGrid minColumn="18rem">
            {projects && (
              <LabeledSelect helpNotNeeded
                label="Project" required
                value={projectId}
                onChange={setProjectId}
                options={projects.map((p) => ({ value: p.id, label: p.name }))}
                placeholder="Select a project…"
              />
            )}
            <LabeledSelect helpNotNeeded
              label="Standard" required
              value={standardId}
              onChange={setStandardId}
              options={standards.filter((s) => !s.is_withdrawn).map((s) => ({ value: s.id, label: `${s.reference} — ${s.name}` }))}
              placeholder="Select a standard…"
            />
            {standardId && (
              versions === null ? (
                <Spinner />
              ) : versions.length === 0 ? (
                <p className="text-muted" style={{ margin: 0 }}>This standard has no published version to assign.</p>
              ) : (
                <LabeledSelect helpNotNeeded
                  label="Version" ariaLabel="Standard version" required
                  value={versionId} onChange={setVersionId}
                  options={versions.map((v) => ({ value: v.id, label: v.version_label }))} placeholder={null}
                />
              )
            )}
            <DateField help={COMPLIANCE_HELP.targetComplianceDate} label="Target compliance date" value={targetDate} onChange={setTargetDate} />
          </FormGrid>
        )}
        <FormActions
          onCancel={onCancel}
          onSave={() => onSave({
            standard_id: standardId, standard_version_id: versionId, target_compliance_date: targetDate || null,
            ...(projects ? { project_id: projectId } : {}),
          })}
          saveLabel="Assign"
          saveDisabled={!standardId || !versionId || (projects !== undefined && !projectId)}
        />
      </div>
    </Modal>
  );
}
