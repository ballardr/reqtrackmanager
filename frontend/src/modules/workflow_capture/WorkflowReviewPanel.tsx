/**
 * Module: modules/workflow_capture/WorkflowReviewPanel
 *
 * Whether changes made to a workflow during its review are guarded, on Project Admin and Organisation Admin. A project
 * chooses its own value or inherits; the organisation sets the default and may stop projects choosing. A change saves at
 * once and confirms with a toast; the server enforces who may change it.
 */
import { useState } from "react";

import { CheckboxField } from "../../components/FormFields";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { workflowReviewSettingsApi, type WorkflowReviewSettingsApi } from "./api";
import { WORKFLOW_HELP } from "./help";
import {
  APPROVAL_SOURCE_LABEL, REVIEW_GUARD_LABEL, type OrgReviewSettings, type ProjectReviewSettings,
} from "./types";

/** The `<select>` value meaning "no setting of its own". */
const INHERIT = "";

const label = (guarded: boolean) => REVIEW_GUARD_LABEL[guarded ? "guarded" : "not_guarded"];

/**
 * @param projectId The project whose setting this edits.
 * @param client The calls (the live ones by default); injectable for stories.
 */
export function ProjectWorkflowReviewPanel({
  projectId, client = workflowReviewSettingsApi,
}: { projectId: string; client?: WorkflowReviewSettingsApi }) {
  const { showToast } = useToast();
  const [settings, setSettings] = useState<ProjectReviewSettings | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useLoadOnChange(async () => {
    try {
      setSettings(await client.project(projectId));
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, "Could not load the review guard."));
    }
  }, [projectId]);

  async function change(value: string) {
    try {
      setSettings(await client.setProject(projectId, value === INHERIT ? null : value === "guarded"));
      showToast("Review guard saved.");
    } catch (err) {
      showToast(toErrorMessage(err, "Could not save the review guard."), "error");
    }
  }

  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (settings === null) return <Spinner />;
  const own = settings.own_review_guard;
  return (
    <div className="stack">
      <LabeledSelect
        help={WORKFLOW_HELP.reviewGuardProject}
        label="Changes during review"
        value={own === null ? INHERIT : own ? "guarded" : "not_guarded"}
        placeholder={null}
        disabled={settings.locked}
        onChange={(value) => void change(value)}
        options={[
          { value: INHERIT, label: "Inherit" },
          { value: "guarded", label: REVIEW_GUARD_LABEL.guarded },
          { value: "not_guarded", label: REVIEW_GUARD_LABEL.not_guarded },
        ]}
      />
      {settings.locked && <p className="text-muted">The organisation does not let projects change the review guard.</p>}
      <p className="text-muted" data-testid="workflow-review-effective">
        In effect: {label(settings.review_guard)}, from {APPROVAL_SOURCE_LABEL[settings.source]}.
      </p>
    </div>
  );
}

/**
 * @param orgId The organisation whose default this edits.
 * @param client The calls (the live ones by default); injectable for stories.
 */
export function OrgWorkflowReviewPanel({
  orgId, client = workflowReviewSettingsApi,
}: { orgId: string; client?: WorkflowReviewSettingsApi }) {
  const { showToast } = useToast();
  const [settings, setSettings] = useState<OrgReviewSettings | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useLoadOnChange(async () => {
    try {
      setSettings(await client.organization(orgId));
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, "Could not load the review guard."));
    }
  }, [orgId]);

  async function change(next: OrgReviewSettings) {
    try {
      setSettings(await client.setOrganization(orgId, next));
      showToast("Review guard saved.");
    } catch (err) {
      showToast(toErrorMessage(err, "Could not save the review guard."), "error");
    }
  }

  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (settings === null) return <Spinner />;
  return (
    <div className="stack">
      <CheckboxField
        help={WORKFLOW_HELP.reviewGuardOrg}
        heading="Changes during review"
        label="Guard changes made during review"
        checked={settings.review_guard}
        onChange={(checked) => void change({ ...settings, review_guard: checked })}
      />
      <CheckboxField
        help={WORKFLOW_HELP.reviewGuardLock}
        heading="Project choice of review guard"
        label="Projects cannot change the review guard"
        checked={settings.locked}
        onChange={(checked) => void change({ ...settings, locked: checked })}
      />
    </div>
  );
}
