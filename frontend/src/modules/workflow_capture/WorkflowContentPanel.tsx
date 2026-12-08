/**
 * Module: modules/workflow_capture/WorkflowContentPanel
 *
 * What diagrams a workflow needs before it may be submitted or activated, on Project Admin and Organisation Admin. A
 * project chooses its own rule or inherits; the organisation sets the default and may stop projects choosing. A change
 * saves at once and confirms with a toast; the server enforces who may change it.
 */
import { useState } from "react";

import { CheckboxField } from "../../components/FormFields";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { labelOptions } from "../../utils/labelOptions";
import { workflowContentSettingsApi, type WorkflowContentSettingsApi } from "./api";
import { WORKFLOW_HELP } from "./help";
import {
  APPROVAL_SOURCE_LABEL, CONTENT_RULE_LABEL, type ContentRule, type OrgContentSettings, type ProjectContentSettings,
} from "./types";

/** The `<select>` value meaning "no rule of its own". */
const INHERIT = "";

/**
 * @param projectId The project whose rule this edits.
 * @param client The calls (the live ones by default); injectable for stories.
 */
export function ProjectWorkflowContentPanel({
  projectId, client = workflowContentSettingsApi,
}: { projectId: string; client?: WorkflowContentSettingsApi }) {
  const { showToast } = useToast();
  const [settings, setSettings] = useState<ProjectContentSettings | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useLoadOnChange(async () => {
    try {
      setSettings(await client.project(projectId));
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, "Could not load the workflow diagram rule."));
    }
  }, [projectId]);

  async function change(value: string) {
    try {
      setSettings(await client.setProject(projectId, value === INHERIT ? null : (value as ContentRule)));
      showToast("Diagram rule saved.");
    } catch (err) {
      showToast(toErrorMessage(err, "Could not save the diagram rule."), "error");
    }
  }

  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (settings === null) return <Spinner />;
  return (
    <div className="stack">
      <LabeledSelect
        help={WORKFLOW_HELP.contentProject}
        label="Diagrams needed to activate"
        value={settings.own_content_rule ?? INHERIT}
        placeholder={null}
        disabled={settings.locked}
        onChange={(value) => void change(value)}
        options={[{ value: INHERIT, label: "Inherit" }, ...labelOptions(CONTENT_RULE_LABEL)]}
      />
      {settings.locked && <p className="text-muted">The organisation does not let projects change the diagram rule.</p>}
      <p className="text-muted" data-testid="workflow-content-effective">
        In effect: {CONTENT_RULE_LABEL[settings.content_rule]}, from {APPROVAL_SOURCE_LABEL[settings.source]}.
      </p>
    </div>
  );
}

/**
 * @param orgId The organisation whose rule this edits.
 * @param client The calls (the live ones by default); injectable for stories.
 */
export function OrgWorkflowContentPanel({
  orgId, client = workflowContentSettingsApi,
}: { orgId: string; client?: WorkflowContentSettingsApi }) {
  const { showToast } = useToast();
  const [settings, setSettings] = useState<OrgContentSettings | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useLoadOnChange(async () => {
    try {
      setSettings(await client.organization(orgId));
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, "Could not load the workflow diagram rule."));
    }
  }, [orgId]);

  async function change(next: OrgContentSettings) {
    try {
      setSettings(await client.setOrganization(orgId, next));
      showToast("Diagram rule saved.");
    } catch (err) {
      showToast(toErrorMessage(err, "Could not save the diagram rule."), "error");
    }
  }

  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (settings === null) return <Spinner />;
  return (
    <div className="stack">
      <LabeledSelect
        help={WORKFLOW_HELP.contentOrg}
        label="Diagrams needed to activate"
        value={settings.content_rule}
        placeholder={null}
        onChange={(value) => void change({ ...settings, content_rule: value as ContentRule })}
        options={labelOptions(CONTENT_RULE_LABEL)}
      />
      <CheckboxField
        help={WORKFLOW_HELP.contentLock}
        heading="Project choice of diagram rule"
        label="Projects cannot change the diagram rule"
        checked={settings.locked}
        onChange={(checked) => void change({ ...settings, locked: checked })}
      />
    </div>
  );
}
