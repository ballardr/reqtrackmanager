/**
 * Module: modules/traceability/SetupFileImportModal
 *
 * The dialog that imports a module setup file: choose the file, choose the sections and Merge or Replace, read the server's
 * preview of what it would create, change, remove, keep, refuse and skip, then apply.
 *
 * Responsibilities:
 * - Read the chosen file in the browser (`readSetupFile`) and ask the server for the plan (`setupFileApi.preview*`); the plan
 *   shown is always the server's, and is asked for again whenever a choice changes (a slower, older answer is dropped).
 * - Offer a box for each section of the file that this level knows (an unavailable section is unchecked and unavailable, with its
 *   reason in a tooltip), the Merge or Replace choice, and, for the governance policy section, the per-profile destinations
 *   (`PolicyDestinationFields`, as the policy import dialog).
 * - Apply with the fingerprint of the plan shown; Replace asks for a confirmation first because it removes settings. A
 *   refusal because the setup has changed asks for a new preview.
 *
 * Design decisions: Import is available only while the plan would write something, and the whole plan is drawn
 * (`SetupPlanView`) so a person never applies a change that was not shown. A `Modal` with its action in the header. Replace is
 * confirmed at Tier 1 (`ConfirmDialog`): what it removes is shown in the preview and a setting can be set up again.
 *
 * Dependencies: `setupFileApi`, `setupFile`, `SetupPlanView`, `PolicyDestinationFields`, `Modal`, `FormActions`, `FileField`.
 */
import { useRef, useState } from "react";

import { ConfirmDialog } from "../../components/ConfirmDialog";
import { FieldCaption } from "../../components/FieldHelp";
import { FileField } from "../../components/FormFields";
import { FormActions } from "../../components/FormActions";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { setupFileApi } from "./api";
import { GOVERNANCE_HELP } from "./help";
import { PolicyDestinationFields } from "./PolicyDestinationFields";
import type { PolicyFileScope } from "./PolicyFileExportModal";
import { POLICY_SECTION_KEY, readSetupFile, setupChoices } from "./setupFile";
import { SetupPlanView } from "./SetupPlanView";
import { SetupSectionList } from "./SetupSectionList";
import type { SetupFile, SetupPlan, SetupSection } from "./types";
import { usePolicyChoices } from "./usePolicyChoices";

type Mode = "merge" | "replace";

const MODE_OPTIONS: Array<{ value: Mode; label: string }> = [
  { value: "merge", label: "Merge" },
  { value: "replace", label: "Replace" },
];

/** @param file The setup file. @returns The profile names of its governance policy section, or none when it has no such section. */
function policyProfileNames(file: SetupFile | null): string[] {
  const data = file?.sections[POLICY_SECTION_KEY] as { profiles?: unknown } | undefined;
  if (!data || !Array.isArray(data.profiles)) return [];
  return data.profiles.map((p) => String((p as { name?: unknown } | null)?.name ?? "")).filter((name) => name !== "");
}

/**
 * @param scope The organisation or project imported into.
 * @param existingNames The names of the profiles the owner already has, offered as destinations for the policy section.
 * @param onClose Closes the dialog.
 * @param onApplied Called after an import was applied, so the page reloads.
 */
export function SetupFileImportModal({
  scope, existingNames, onClose, onApplied,
}: { scope: PolicyFileScope; existingNames: string[]; onClose: () => void; onApplied: () => void }) {
  const { showToast } = useToast();
  const organisation = scope.kind === "organisation";
  const [sections, setSections] = useState<SetupSection[] | null>(null);
  const [file, setFile] = useState<SetupFile | null>(null);
  // Changes when the file is chosen or the plan must be read again; the file itself is too large to compare on each render.
  const [readCount, setReadCount] = useState(0);
  const [plan, setPlan] = useState<SetupPlan | null>(null);
  const [error, setError] = useState<string | null>(null);
  // An apply that failed is kept while the plan is read again, so the person sees why the plan was asked for anew.
  const [applyError, setApplyError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [mode, setMode] = useState<Mode>("merge");
  const [cleared, setCleared] = useState<Record<string, boolean>>({});
  const latest = useRef(0);
  const policy = usePolicyChoices(policyProfileNames(file));

  const known = new Map((sections ?? []).map((s) => [s.key, s]));
  const fileKeys = file ? Object.keys(file.sections) : [];
  const shown = (sections ?? []).filter((s) => fileKeys.includes(s.key));
  const included = Object.fromEntries(fileKeys.map((key) => {
    const section = known.get(key);
    return [key, section ? section.available && !cleared[key] : true];
  }));
  const policyOn = included[POLICY_SECTION_KEY] === true && POLICY_SECTION_KEY in (file?.sections ?? {});
  const options = policyOn ? { [POLICY_SECTION_KEY]: policy.choices } : {};
  const choices = setupChoices(fileKeys, included, mode === "replace", options);
  const incomplete = policyOn && policy.incomplete;

  useLoadOnChange(async () => {
    try {
      setSections(organisation ? await setupFileApi.sectionsOrganization(scope.organizationId) : await setupFileApi.sectionsProject(scope.projectId));
    } catch (err) {
      setError(toErrorMessage(err, "The sections of the setup file could not be loaded."));
    }
  }, [scope.kind, organisation ? scope.organizationId : scope.projectId]);

  // The plan is the server's, asked for again when the file or a choice changes; a slower, older answer is dropped.
  useLoadOnChange(
    async () => {
      const request = ++latest.current;
      if (!file || !sections || incomplete) return;
      setLoading(true);
      try {
        const next = organisation
          ? await setupFileApi.previewOrganization(scope.organizationId, file, choices)
          : await setupFileApi.previewProject(scope.projectId, file, choices);
        if (request === latest.current) { setPlan(next); setError(null); }
      } catch (err) {
        if (request === latest.current) { setPlan(null); setError(toErrorMessage(err, "The setup file could not be read.")); }
      } finally {
        if (request === latest.current) setLoading(false);
      }
    },
    [readCount, JSON.stringify(choices), incomplete, sections !== null],
  );

  /** @param chosen The file the person chose. */
  async function choose(chosen: File | null) {
    setPlan(null);
    setFile(null);
    setError(null);
    setApplyError(null);
    setCleared({});
    policy.reset();
    if (!chosen) return;
    try {
      setFile(await readSetupFile(chosen));
      setReadCount((n) => n + 1);
    } catch (err) {
      setError(toErrorMessage(err, "The file could not be read."));
    }
  }

  /** Applies the plan shown. A change of the setup since the preview asks for a new one. */
  async function apply() {
    setConfirming(false);
    if (!file || !plan) return;
    setBusy(true);
    setApplyError(null);
    try {
      const result = organisation
        ? await setupFileApi.applyOrganization(scope.organizationId, file, choices, plan.digest)
        : await setupFileApi.applyProject(scope.projectId, file, choices, plan.digest);
      const changed = result.counts.section_update ?? 0;
      showToast(`The setup file was imported: ${changed} ${changed === 1 ? "section" : "sections"} changed.`);
      onApplied();
      onClose();
    } catch (err) {
      setApplyError(toErrorMessage(err, "Could not import the setup file."));
      setPlan(null);
      setReadCount((n) => n + 1);
    } finally {
      setBusy(false);
    }
  }

  const removals = plan?.counts.row_remove ?? 0;

  return (
    <>
      <Modal title="Import setup" onClose={onClose} size="lg">
        <div className="stack">
          <FormActions
            error={applyError ?? error} onCancel={onClose} onSave={() => (mode === "replace" ? setConfirming(true) : void apply())}
            saveLabel="Import" saveDisabled={!plan || !plan.can_apply || busy || loading || incomplete}
          />
          <FormGrid minColumn="18rem">
            <FormGridFull>
              <FileField label="Setup file" accept=".json,application/json" onChange={(f) => void choose(f)} help={GOVERNANCE_HELP.setupFileSource} required />
            </FormGridFull>
            {file && (
              <>
                <FormGridFull>
                  <LabeledSelect
                    label="Import mode" value={mode} placeholder={null} options={MODE_OPTIONS}
                    onChange={(value) => setMode(value as Mode)} help={GOVERNANCE_HELP.setupFileMode}
                  />
                </FormGridFull>
                <FormGridFull>
                  <div className="stack">
                    <FieldCaption label="Sections" help={GOVERNANCE_HELP.setupFileSection} />
                    <SetupSectionList
                      sections={shown} ariaLabel="Sections to import" checked={(key) => !cleared[key]}
                      onChange={(key, value) => setCleared((c) => ({ ...c, [key]: !value }))}
                    />
                    {shown.length === 0 && <p className="text-muted">None of the sections in this file can be imported here.</p>}
                  </div>
                </FormGridFull>
                {policyOn && (
                  <PolicyDestinationFields
                    state={policy} existingNames={existingNames}
                    offerOwnPolicies={!organisation && !!(file.sections[POLICY_SECTION_KEY] as { own_policies?: unknown } | undefined)?.own_policies}
                  />
                )}
              </>
            )}
          </FormGrid>
          {loading && !plan && <p role="status" className="text-muted">Reading the file…</p>}
          {plan && <SetupPlanView plan={plan} />}
          {plan && !plan.can_apply && <p role="status" className="text-muted">Nothing in this file would change anything here.</p>}
        </div>
      </Modal>
      {confirming && (
        <ConfirmDialog
          title="Replace setup"
          message={`Replace removes, from each selected section, what the file lacks, except where the preview shows it is kept. This import removes ${removals} ${removals === 1 ? "setting" : "settings"}. Import the file?`}
          confirmLabel="Replace and import"
          onCancel={() => setConfirming(false)}
          onConfirm={() => void apply()}
        />
      )}
    </>
  );
}
