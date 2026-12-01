/**
 * Module: modules/traceability/PolicyFileImportModal
 *
 * The dialog that imports a governance policy file: choose the file, read the preview of what it would create, change,
 * leave as it is, refuse and skip, choose where each profile of the file goes, then apply.
 *
 * Responsibilities:
 * - Read the chosen file in the browser (`readPolicyFile`) and ask the server for the plan (`policyFileApi.preview*`); the
 *   plan shown is always the server's, and is asked for again whenever a choice changes (a slower, older answer is dropped).
 * - Let the person send each file profile to an existing profile or a new name, leave it out, and (for a project) leave the
 *   file's own policy out.
 * - Apply with the fingerprint of the plan shown; a refusal because the policy has changed asks for a new preview.
 *
 * Design decisions: Import is available only while the plan would write something, and the whole plan is drawn
 * (`PolicyPlanView`) so a person never applies a change that was not shown. A `Modal` with its action in the header.
 *
 * Dependencies: `policyFileApi`, `policyFile`, `PolicyPlanView`, `Modal`, `FormActions`, `FileField`, `LabeledSelect`.
 */
import { useRef, useState } from "react";

import { CheckboxField, FileField, TextField } from "../../components/FormFields";
import { FormActions } from "../../components/FormActions";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { policyFileApi } from "./api";
import { GOVERNANCE_HELP } from "./help";
import { importChoices, readPolicyFile } from "./policyFile";
import type { PolicyFileScope } from "./PolicyFileExportModal";
import { PolicyPlanView } from "./PolicyPlanView";
import type { PolicyFile, PolicyPlan } from "./types";

const SAME_NAME = "";
const NEW_PROFILE = "__new__";

/**
 * @param scope The organisation or project imported into.
 * @param existingNames The names of the profiles the owner already has, offered as destinations.
 * @param onClose Closes the dialog.
 * @param onApplied Called after an import was applied, so the list reloads.
 */
export function PolicyFileImportModal({
  scope, existingNames, onClose, onApplied,
}: { scope: PolicyFileScope; existingNames: string[]; onClose: () => void; onApplied: () => void }) {
  const { showToast } = useToast();
  const [file, setFile] = useState<PolicyFile | null>(null);
  // Changes when the file is chosen or the plan must be read again; the file itself is too large to compare on each render.
  const [readCount, setReadCount] = useState(0);
  const [plan, setPlan] = useState<PolicyPlan | null>(null);
  const [error, setError] = useState<string | null>(null);
  // An apply that failed is kept while the plan is read again, so the person sees why the plan was asked for anew.
  const [applyError, setApplyError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [destination, setDestination] = useState<Record<string, string>>({});
  const [newName, setNewName] = useState<Record<string, string>>({});
  const [included, setIncluded] = useState<Record<string, boolean>>({});
  const [ownPolicies, setOwnPolicies] = useState(true);
  const latest = useRef(0);
  const names = file ? file.profiles.map((p) => p.name) : [];
  const targets = Object.fromEntries(names.map((n) => [n, destination[n] === NEW_PROFILE ? (newName[n] ?? "").trim() : destination[n] ?? ""]));
  const choices = importChoices(names, targets, included, ownPolicies);
  const incomplete = names.some((n) => destination[n] === NEW_PROFILE && included[n] !== false && !(newName[n] ?? "").trim());

  // The plan is the server's, asked for again when the file or a choice changes; a slower, older answer is dropped.
  useLoadOnChange(
    async () => {
      const request = ++latest.current;
      if (!file || incomplete) return;
      setLoading(true);
      try {
        const next = scope.kind === "organisation"
          ? await policyFileApi.previewOrganization(scope.organizationId, file, choices)
          : await policyFileApi.previewProject(scope.projectId, file, choices);
        if (request === latest.current) { setPlan(next); setError(null); }
      } catch (err) {
        if (request === latest.current) { setPlan(null); setError(toErrorMessage(err, "The policy file could not be read.")); }
      } finally {
        if (request === latest.current) setLoading(false);
      }
    },
    [readCount, JSON.stringify(choices), incomplete],
  );

  /** @param chosen The file the person chose. */
  async function choose(chosen: File | null) {
    setPlan(null);
    setFile(null);
    setError(null);
    setApplyError(null);
    if (!chosen) return;
    try {
      setFile(await readPolicyFile(chosen));
      setReadCount((n) => n + 1);
    } catch (err) {
      setError(toErrorMessage(err, "The file could not be read."));
    }
  }

  /** Applies the plan shown. A change of the policy since the preview asks for a new one. */
  async function apply() {
    if (!file || !plan) return;
    setBusy(true);
    setApplyError(null);
    try {
      const result = scope.kind === "organisation"
        ? await policyFileApi.applyOrganization(scope.organizationId, file, choices, plan.digest)
        : await policyFileApi.applyProject(scope.projectId, file, choices, plan.digest);
      const created = (result.counts.profile_create ?? 0), changed = (result.counts.profile_update ?? 0);
      showToast(`The policy file was imported: ${created} new and ${changed} changed ${created + changed === 1 ? "profile" : "profiles"}.`);
      onApplied();
      onClose();
    } catch (err) {
      setApplyError(toErrorMessage(err, "Could not import the policy file."));
      setPlan(null);
      setReadCount((n) => n + 1);
    } finally {
      setBusy(false);
    }
  }

  const destinationOptions = [
    { value: SAME_NAME, label: "Same name" },
    ...existingNames.map((n) => ({ value: n, label: n })),
    { value: NEW_PROFILE, label: "A new profile…" },
  ];

  return (
    <Modal title="Import policies" onClose={onClose} size="lg">
      <div className="stack">
        <FormActions
          error={applyError ?? error} onCancel={onClose} onSave={() => void apply()} saveLabel="Import"
          saveDisabled={!plan || !plan.can_apply || busy || loading || incomplete}
        />
        <FormGrid minColumn="18rem">
          <FormGridFull>
            <FileField label="Policy file" accept=".json,application/json" onChange={(f) => void choose(f)} help={GOVERNANCE_HELP.policyFileSource} required />
          </FormGridFull>
          {file && names.map((name) => (
            <FormGridFull key={name}>
              <div className="stack" aria-label={`Destination of ${name}`}>
                <CheckboxField
                  label={name} checked={included[name] !== false} onChange={(checked) => setIncluded((c) => ({ ...c, [name]: checked }))}
                  helpNotNeeded
                />
                {included[name] !== false && (
                  <>
                    <LabeledSelect
                      label="Import into" value={destination[name] ?? SAME_NAME} placeholder={null} options={destinationOptions}
                      onChange={(value) => setDestination((c) => ({ ...c, [name]: value }))}
                      help={GOVERNANCE_HELP.policyFileDestination}
                    />
                    {destination[name] === NEW_PROFILE && (
                      <TextField
                        label="New profile name" value={newName[name] ?? ""} required
                        onChange={(value) => setNewName((c) => ({ ...c, [name]: value }))} help={GOVERNANCE_HELP.policyFileNewName}
                      />
                    )}
                  </>
                )}
              </div>
            </FormGridFull>
          ))}
          {file && scope.kind === "project" && file.own_policies && (
            <FormGridFull>
              <CheckboxField
                label="Import the file's own policy into this project" checked={ownPolicies} onChange={setOwnPolicies}
                help={GOVERNANCE_HELP.policyFileOwnImport}
              />
            </FormGridFull>
          )}
        </FormGrid>
        {loading && !plan && <p role="status" className="text-muted">Reading the file…</p>}
        {plan && <PolicyPlanView profiles={plan.profiles} ownPolicies={plan.own_policies} warnings={plan.warnings} />}
        {plan && !plan.can_apply && <p role="status" className="text-muted">Nothing in this file would change anything here.</p>}
      </div>
    </Modal>
  );
}
