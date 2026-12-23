/**
 * Module: modules/traceability/PolicyFileExportModal
 *
 * The dialog that exports governance policy to a file: the organisation's profiles, or a project's own profiles and,
 * optionally, its own policy rows. The person chooses which profiles go in the file and the dialog saves what the server
 * returns.
 *
 * Responsibilities: list the profiles with a box each (all chosen), send the export request, save the file and report it.
 *
 * A project's file can carry the policy in effect for the project (every profile that applies, whoever owns it) in place of its own profiles.
 *
 * Design decisions: a `Modal` whose action sits in its header (`FormActions`). Nothing is exported until Export is chosen,
 * because the file can hold a person's email address.
 *
 * Dependencies: `policyFileApi`, `savePolicyFile`, `Modal`, `FormActions`, `CheckboxField`, `useMutation`.
 */
import { useState } from "react";

import { FieldCaption } from "../../components/FieldHelp";
import { CheckboxField } from "../../components/FormFields";
import { FormActions } from "../../components/FormActions";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { Modal } from "../../components/Modal";
import { useMutation } from "../../hooks/useMutation";
import { policyFileApi } from "./api";
import { GOVERNANCE_HELP } from "./help";
import { savePolicyFile } from "./policyFile";
import type { Profile } from "./types";

/** Where the export is made: the organisation's profiles or one project's. */
export type PolicyFileScope = { kind: "organisation"; organizationId: string } | { kind: "project"; projectId: string };

/**
 * @param scope The organisation or project exported from.
 * @param profiles The profiles the owner has, offered for export.
 * @param onClose Closes the dialog.
 */
export function PolicyFileExportModal({
  scope, profiles, onClose,
}: { scope: PolicyFileScope; profiles: Profile[]; onClose: () => void }) {
  const run = useMutation();
  const [chosen, setChosen] = useState<Record<string, boolean>>(() => Object.fromEntries(profiles.map((p) => [p.id, true])));
  const [ownPolicies, setOwnPolicies] = useState(true);
  const [inEffect, setInEffect] = useState(false);
  const [busy, setBusy] = useState(false);
  const ids = profiles.filter((p) => chosen[p.id]).map((p) => p.id);
  const nothing = !inEffect && ids.length === 0 && !(scope.kind === "project" && ownPolicies);

  /** Exports the chosen profiles and saves the file; the dialog stays open when the request fails. */
  async function save() {
    setBusy(true);
    const ok = await run(
      async () => {
        const ofAll = ids.length === profiles.length ? [] : ids;
        const file = scope.kind === "organisation"
          ? await policyFileApi.exportOrganization(scope.organizationId, ofAll)
          : await policyFileApi.exportProject(scope.projectId, inEffect ? [] : ofAll, ownPolicies || inEffect, inEffect ? { scope: "in_effect" } : {});
        savePolicyFile(file, scope.kind === "organisation" ? "governance-profiles" : "project-governance-policy");
      },
      { success: "The policy file was exported.", failure: "Could not export the policy file." },
    );
    setBusy(false);
    if (ok) onClose();
  }

  return (
    <Modal title="Export policies" onClose={onClose}>
      <div className="stack">
        <FormActions onCancel={onClose} onSave={() => void save()} saveLabel="Export" saveDisabled={busy || nothing} />
        <FormGrid>
          <FormGridFull>
            {profiles.length === 0 ? (
              <p className="text-muted">There are no profiles to export.</p>
            ) : (
              <div className="stack" role="group" aria-label="Profiles to export">
                <FieldCaption label="Profiles" help={GOVERNANCE_HELP.policyFileProfiles} />
                {profiles.map((profile) => (
                  <CheckboxField
                    key={profile.id} label={profile.name} checked={inEffect || !!chosen[profile.id]} disabled={inEffect}
                    onChange={(checked) => setChosen((current) => ({ ...current, [profile.id]: checked }))} helpNotNeeded
                  />
                ))}
              </div>
            )}
          </FormGridFull>
          {scope.kind === "project" && (
            <FormGridFull>
              <CheckboxField
                label="Include the project's own policy" checked={ownPolicies || inEffect} disabled={inEffect} onChange={setOwnPolicies}
                help={GOVERNANCE_HELP.policyFileOwnPolicy}
              />
              <CheckboxField
                label="Policy in effect for the project" checked={inEffect} onChange={setInEffect}
                help={GOVERNANCE_HELP.policyFileInEffect}
              />
            </FormGridFull>
          )}
        </FormGrid>
      </div>
    </Modal>
  );
}
