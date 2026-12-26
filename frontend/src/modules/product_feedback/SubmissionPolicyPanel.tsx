/**
 * Module: modules/product_feedback/SubmissionPolicyPanel
 *
 * The project's Product feedback settings on Project Admin: who may submit a request, any project member (the
 * default) or triagers only (triagers can always edit, merge and decide requests whichever is chosen), and the
 * default order of the sections on a request's page (a person can still arrange their own). One Save
 * stores both, sending only what changed; changing them is for someone who manages the project.
 */
import { useState } from "react";

import { CollapsibleSection } from "../../components/CollapsibleSection";
import { FieldCaption } from "../../components/FieldHelp";
import { LabeledSelect } from "../../components/LabeledSelect";
import { SectionOrderEditor } from "../../components/SectionOrderEditor";
import { SettingsForm } from "../../components/SettingsForm";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { applySectionOrder } from "../../utils/sectionOrder";
import { projectRequestApi } from "./api";
import { PRODUCT_FEEDBACK_HELP } from "./help";
import { REQUEST_PAGE_SECTIONS, REQUEST_SECTION_KEYS } from "./requestSections";
import { SUBMISSION_POLICY_LABEL, type FeedbackSettings, type SubmissionPolicy } from "./types";

/** @param projectId The project whose setting this edits. */
export function SubmissionPolicyPanel({ projectId }: { projectId: string }) {
  const [stored, setStored] = useState<FeedbackSettings | null>(null);
  /** The unsaved choices: `null` and `undefined` while they are the stored ones (a `null` order is the built-in one). */
  const [draftPolicy, setDraftPolicy] = useState<SubmissionPolicy | null>(null);
  const [draftSections, setDraftSections] = useState<string[] | null | undefined>(undefined);
  const [loadError, setLoadError] = useState<string | null>(null);

  useLoadOnChange(async () => {
    try {
      setStored(await projectRequestApi.getSettings(projectId));
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, "Could not load the Product feedback settings."));
    }
  }, [projectId]);

  const policy = draftPolicy ?? stored?.submission_policy ?? null;
  const sections = draftSections === undefined ? stored?.request_page_sections ?? null : draftSections;
  const policyChanged = policy !== stored?.submission_policy;
  const sectionsChanged = JSON.stringify(sections) !== JSON.stringify(stored?.request_page_sections ?? null);

  /** Stores each changed setting, forgetting its draft once stored. */
  async function save() {
    if (policyChanged && policy) {
      setStored(await projectRequestApi.setSubmissionPolicy(projectId, policy));
      setDraftPolicy(null);
    }
    if (sectionsChanged) {
      setStored(await projectRequestApi.setRequestPageSections(projectId, sections));
      setDraftSections(undefined);
    }
  }

  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (policy === null) return <Spinner />;
  return (
    <CollapsibleSection sectionKey="productFeedback.settings" title="Product feedback settings" collapsible={false}>
      <SettingsForm dirty={policyChanged || sectionsChanged} onSave={save} successMessage="Product feedback settings saved." saveName="Save Product feedback settings">
        <LabeledSelect
          help={PRODUCT_FEEDBACK_HELP.submissionPolicy} label="Who can submit a request" value={policy} placeholder={null}
          onChange={(next) => setDraftPolicy(next as SubmissionPolicy)}
          options={Object.entries(SUBMISSION_POLICY_LABEL).map(([value, label]) => ({ value, label }))}
        />
        <div className="stack" style={{ gap: "var(--space-1)" }}>
          <FieldCaption label="Order of the sections on a request's page" help={PRODUCT_FEEDBACK_HELP.requestPageSections} muted />
          <SectionOrderEditor
            sections={REQUEST_PAGE_SECTIONS} order={applySectionOrder(REQUEST_SECTION_KEYS, sections)}
            onChange={setDraftSections} onReset={() => setDraftSections(null)}
            resetLabel="Use the built-in order" resetDisabled={sections === null} ariaLabel="Request page section order"
          />
        </div>
      </SettingsForm>
    </CollapsibleSection>
  );
}
