/**
 * Module: modules/workflow_capture/WorkflowSettingsPanel
 *
 * The workflow's own settings, drawn in the Configuration tab: the visible views, lane labels, line names, connection
 * routing, boundary events and default failure handling, and the lists of pools, lanes, areas and stages.
 *
 * Responsibilities:
 * - Store each choice list and the visible views as soon as one is changed, with a toast, and show the stored value again
 *   with the error when the save fails.
 * - Hold the default failure mode and its step as one draft with one Save in the heading of their own group (typed text is
 *   never stored per key).
 * - Report a save refused because another person saved first, with a Reload.
 * - Draw the lists of pools, lanes, areas and stages (`WorkflowStructure`).
 *
 * Design decisions:
 * - The settings are stored through the workflow's own update endpoint, naming only the fields changed, so the version
 *   lock, the audit event and the reopening of an approved workflow are the edit dialog's. The visible views have their
 *   own endpoint (the server keeps what a hidden view stores) so switching one never waits for Save.
 * - Every control is unavailable while a save is in flight and until the page has loaded the stored result, so a second
 *   change never quotes a version that has just moved.
 * - A failure draft remembers the stored values it started from; when someone else changes them it is reported as stale
 *   and Save is unavailable until the person discards the draft.
 * - The fields are the dialog's own (`WorkflowSettingFields`); the BPMN and Service blueprint views carry none of this
 *   beside their diagrams.
 * - A viewer sees the same groups with every list unavailable and the failure mode as formatted text.
 *
 * External dependencies: `WorkflowSettingFields`, `WorkflowStructure`, the module's API.
 */
import { useState } from "react";

import { ApiError } from "../../api/client";
import { CheckboxField } from "../../components/FormFields";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { HeadedSection } from "../../components/HeadedSection";
import { MarkdownView } from "../../components/MarkdownView";
import { RecordFieldGroup } from "../../components/RecordDetailParts";
import { SettingsForm } from "../../components/SettingsForm";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import type { WorkflowApi, WorkflowScope } from "./api";
import { failureHandlerOptions } from "./failureHandlers";
import { WORKFLOW_HELP } from "./help";
import {
  VIEW_KIND_LABEL, VIEW_KINDS, type FailureSettings, type SettingChoices, type ViewKind, type WorkflowContent, type WorkflowDetail,
} from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";
import { useWorkflowCode } from "./useWorkflowCode";
import { WorkflowFailureFields, WorkflowSettingChoices } from "./WorkflowSettingFields";
import { WorkflowStructure } from "./WorkflowStructure";

/** The widest the default failure mode is read at, so a long paragraph does not run across the card. */
const TEXT_WIDTH = "44rem";

/** What the failure draft was started from, with the draft. */
interface FailureDraft {
  base: FailureSettings;
  value: FailureSettings;
}

const sameFailure = (a: FailureSettings, b: FailureSettings) =>
  a.default_failure_description === b.default_failure_description && a.default_failure_step_id === b.default_failure_step_id;

/** The step is sent only while the failure mode is described; the server refuses a step with no description. */
const storable = (value: FailureSettings): FailureSettings => ({
  default_failure_description: value.default_failure_description,
  default_failure_step_id: value.default_failure_description.trim() ? value.default_failure_step_id : null,
});

/**
 * @param content The edited content.
 * @param editor The editor whose content is changed.
 * @param editable Whether the viewer may change the content (the pools, lanes, areas, stages and visible views).
 * @param canChangeSettings Whether the viewer may change the workflow's own settings.
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param workflow The workflow as the page loaded it.
 * @param onChanged Called after a setting or the visible views were stored, to load the workflow again.
 * @param context Words only a screen reader hears, telling these groups from those of another workflow ("of WFL-001").
 */
export function WorkflowSettingsPanel({
  content, editor, editable, canChangeSettings, client, scope, workflow, onChanged, context,
}: {
  content: WorkflowContent;
  editor: Pick<WorkflowEditor, "edit">;
  editable: boolean;
  canChangeSettings: boolean;
  client: WorkflowApi;
  scope: WorkflowScope;
  workflow: WorkflowDetail;
  onChanged: () => void;
  context?: string;
}) {
  const { showToast } = useToast();
  const codeOf = useWorkflowCode(workflow.organization_id);
  const [inFlight, setInFlight] = useState(false);
  // What was just stored, shown until the page loads the workflow again (a new object replaces the one it was stored on).
  const [stored, setStored] = useState<{ loaded: WorkflowDetail; choices: Partial<SettingChoices>; failure?: FailureSettings } | null>(null);
  const [draft, setDraft] = useState<FailureDraft | null>(null);
  const [conflict, setConflict] = useState(false);

  const waiting = stored !== null && stored.loaded === workflow;
  const busy = inFlight || waiting;
  const choices: SettingChoices = { ...workflow, ...(waiting ? stored.choices : {}) };
  const failure: FailureSettings = (waiting && stored.failure) || {
    default_failure_description: workflow.default_failure_description,
    default_failure_step_id: workflow.default_failure_step_id,
  };
  const stale = draft !== null && !sameFailure(draft.base, failure);
  const shownFailure = draft?.value ?? failure;
  const dirty = draft !== null && !sameFailure(storable(draft.value), failure);

  /** Runs one store, then asks the page to load the workflow again. Rejects with the server's refusal. */
  async function store(call: () => Promise<unknown>, shown: { choices?: Partial<SettingChoices>; failure?: FailureSettings } = {}) {
    setInFlight(true);
    setConflict(false);
    setStored({ loaded: workflow, choices: shown.choices ?? {}, failure: shown.failure });
    try {
      await call();
      onChanged();
    } catch (err) {
      setStored(null);
      throw err;
    } finally {
      setInFlight(false);
    }
  }

  /** Reports a refusal: a save another person got in ahead of is a conflict, any other is a toast. */
  function report(err: unknown, failed: string) {
    if (err instanceof ApiError && err.status === 409) setConflict(true);
    else showToast(toErrorMessage(err, failed), "error");
  }

  async function change(call: () => Promise<unknown>, done: string, failed: string, shown: Partial<SettingChoices> = {}) {
    try {
      await store(call, { choices: shown });
      showToast(done);
    } catch (err) {
      report(err, failed);
    }
  }

  const changeChoice = <K extends keyof SettingChoices>(key: K, value: SettingChoices[K]) =>
    change(
      () => client.updateSettings(scope, workflow.id, workflow.row_version, { [key]: value }),
      "Setting saved.", "The setting could not be saved.", { [key]: value },
    );

  const changeViews = (next: ViewKind[]) =>
    change(() => client.setViews(scope, workflow.id, next), "Visible views saved.", "The visible views could not be changed.");

  /** Stores the failure draft; resolves `false` (nothing stored, no confirmation) when another person saved first. */
  async function saveFailure() {
    if (!draft) return undefined;
    const sent = storable(draft.value);
    try {
      await store(() => client.updateSettings(scope, workflow.id, workflow.row_version, sent), { failure: sent });
      setDraft(null);
      return undefined;
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setConflict(true);
        return false;
      }
      throw err;
    }
  }

  const hidden = new Set(content.hidden_views);
  return (
    <div className="stack">
      <HeadedSection title="Workflow settings" context={context}>
        {conflict && (
          <div role="alert" className="row" style={{ color: "var(--color-danger)", justifyContent: "space-between" }}>
            <span>Another person changed this workflow first, so nothing was saved. Reload to see their change, then make yours again.</span>
            <button type="button" className="btn btn-sm" onClick={() => { setConflict(false); onChanged(); }}>Reload</button>
          </div>
        )}
        <FormGrid minColumn="13rem" legend={false}>
          <WorkflowSettingChoices values={choices} onChange={(key, value) => void changeChoice(key, value)} disabled={!canChangeSettings || busy} />
          <FormGridFull>
            <RecordFieldGroup label="Visible views" help={WORKFLOW_HELP.views}>
              <div className="row" role="group" aria-label="Visible views" style={{ gap: "var(--space-2) var(--space-5)" }}>
                {VIEW_KINDS.map((view) => {
                  const last = !hidden.has(view) && VIEW_KINDS.length - hidden.size <= 1;
                  return (
                    <CheckboxField
                      key={view} label={VIEW_KIND_LABEL[view]} checked={!hidden.has(view)} disabled={!editable || busy || last}
                      title={last ? "At least one view stays visible." : undefined} ariaLabel={`Show the ${VIEW_KIND_LABEL[view]} view`} helpNotNeeded
                      onChange={(on) => void changeViews(VIEW_KINDS.filter((v) => (v === view ? !on : hidden.has(v))))}
                    />
                  );
                })}
              </div>
            </RecordFieldGroup>
          </FormGridFull>
          {canChangeSettings ? (
            <FormGridFull>
              <HeadedSection title="Failure handling" context={context} level={4}>
                <SettingsForm
                  dirty={dirty && !busy && !stale} onSave={saveFailure} successMessage="Default failure mode saved." saveName="Save failure handling"
                >
                  <FormGrid minColumn="18rem" legend={false}>
                    <WorkflowFailureFields
                      values={shownFailure} disabled={busy}
                      onChange={(value) => setDraft({ base: draft?.base ?? failure, value })}
                      handlers={failureHandlerOptions(content.steps, codeOf)}
                    />
                  </FormGrid>
                  {stale && (
                    <div role="alert" className="row" style={{ color: "var(--color-danger)", justifyContent: "space-between" }}>
                      <span>Another person changed the default failure mode while you were editing it.</span>
                      <button type="button" className="btn btn-sm" onClick={() => setDraft(null)}>Discard my changes</button>
                    </div>
                  )}
                </SettingsForm>
              </HeadedSection>
            </FormGridFull>
          ) : workflow.default_failure_description && (
            <FormGridFull>
              <div style={{ maxWidth: TEXT_WIDTH }}>
                <RecordFieldGroup label="Default failure mode" help={WORKFLOW_HELP.defaultFailure}>
                  <MarkdownView text={workflow.default_failure_description} />
                </RecordFieldGroup>
              </div>
            </FormGridFull>
          )}
        </FormGrid>
      </HeadedSection>
      <WorkflowStructure
        content={content} editor={editor} editable={editable} client={client} scope={scope} workflowId={workflow.id}
        context={context}
      />
    </div>
  );
}
