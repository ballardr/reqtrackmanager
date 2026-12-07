/**
 * Module: modules/workflow_capture/WorkflowApprovalPanel
 *
 * Whether workflows need approval, on Project Admin and Organisation Admin. A project chooses its own value or inherits;
 * the organisation sets the default and may stop projects choosing. A change saves at once and confirms with a toast;
 * the server enforces who may change it.
 */
import { useState } from "react";

import { CheckboxField } from "../../components/FormFields";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { workflowSettingsApi, type WorkflowSettingsApi } from "./api";
import { WORKFLOW_HELP } from "./help";
import {
  APPROVAL_REQUIRED_LABEL, APPROVAL_SOURCE_LABEL, type OrgApprovalSettings, type ProjectApprovalSettings,
} from "./types";

/** The `<select>` value meaning "no setting of its own". */
const INHERIT = "";

const label = (required: boolean) => APPROVAL_REQUIRED_LABEL[required ? "required" : "not_required"];

/**
 * @param projectId The project whose setting this edits.
 * @param client The calls (the live ones by default); injectable for stories.
 */
export function ProjectWorkflowApprovalPanel({
  projectId, client = workflowSettingsApi,
}: { projectId: string; client?: WorkflowSettingsApi }) {
  const { showToast } = useToast();
  const [settings, setSettings] = useState<ProjectApprovalSettings | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useLoadOnChange(async () => {
    try {
      setSettings(await client.project(projectId));
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, "Could not load the workflow approval setting."));
    }
  }, [projectId]);

  async function change(value: string) {
    try {
      setSettings(await client.setProject(projectId, value === INHERIT ? null : value === "required"));
      showToast("Approval setting saved.");
    } catch (err) {
      showToast(toErrorMessage(err, "Could not save the approval setting."), "error");
    }
  }

  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (settings === null) return <Spinner />;
  const own = settings.own_approval_required;
  return (
    <div className="stack">
      <LabeledSelect
        help={WORKFLOW_HELP.approvalProject}
        label="Approval of workflows"
        value={own === null ? INHERIT : own ? "required" : "not_required"}
        placeholder={null}
        disabled={settings.locked}
        onChange={(value) => void change(value)}
        options={[
          { value: INHERIT, label: "Inherit" },
          { value: "required", label: APPROVAL_REQUIRED_LABEL.required },
          { value: "not_required", label: APPROVAL_REQUIRED_LABEL.not_required },
        ]}
      />
      {settings.locked && <p className="text-muted">The organisation does not let projects change this setting.</p>}
      <p className="text-muted" data-testid="workflow-approval-effective">
        In effect: {label(settings.approval_required)}, from {APPROVAL_SOURCE_LABEL[settings.source]}.
      </p>
    </div>
  );
}

/**
 * @param orgId The organisation whose default this edits.
 * @param client The calls (the live ones by default); injectable for stories.
 */
export function OrgWorkflowApprovalPanel({ orgId, client = workflowSettingsApi }: { orgId: string; client?: WorkflowSettingsApi }) {
  const { showToast } = useToast();
  const [settings, setSettings] = useState<OrgApprovalSettings | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useLoadOnChange(async () => {
    try {
      setSettings(await client.organization(orgId));
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, "Could not load the workflow approval setting."));
    }
  }, [orgId]);

  async function change(next: OrgApprovalSettings) {
    try {
      setSettings(await client.setOrganization(orgId, next));
      showToast("Approval setting saved.");
    } catch (err) {
      showToast(toErrorMessage(err, "Could not save the approval setting."), "error");
    }
  }

  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (settings === null) return <Spinner />;
  return (
    <div className="stack">
      <CheckboxField
        help={WORKFLOW_HELP.approvalOrg}
        heading="Approval of workflows"
        label="Require approval"
        checked={settings.approval_required}
        onChange={(checked) => void change({ ...settings, approval_required: checked })}
      />
      <CheckboxField
        help={WORKFLOW_HELP.approvalLock}
        heading="Project choice"
        label="Projects cannot change this setting"
        checked={settings.locked}
        onChange={(checked) => void change({ ...settings, locked: checked })}
      />
    </div>
  );
}
