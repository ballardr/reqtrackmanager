/**
 * Module: modules/traceability/SetupFileExportModal
 *
 * The dialog that exports the module's setup to one file: the organisation's, or a project's. The person chooses which
 * sections go in the file and the dialog saves what the server returns.
 *
 * Responsibilities: list the sections the level can carry with a box each (every available section chosen, an unavailable one
 * unchecked and unavailable with its reason in a tooltip), send the export request, save the file and report it.
 *
 * Design decisions: a `Modal` whose action sits in its header (`FormActions`). Nothing is exported until Export is chosen,
 * because the file can hold a person's email address.
 *
 * Dependencies: `setupFileApi`, `saveSetupFile`, `SetupSectionList`, `Modal`, `FormActions`, `useMutation`.
 */
import { useState } from "react";

import { FieldCaption } from "../../components/FieldHelp";
import { FormActions } from "../../components/FormActions";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { LoadFailed } from "../../components/LoadFailed";
import { Modal } from "../../components/Modal";
import { Spinner } from "../../components/Spinner";
import { useStrings } from "../../context/TerminologyContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useMutation } from "../../hooks/useMutation";
import { setupFileApi } from "./api";
import { GOVERNANCE_HELP } from "./help";
import type { PolicyFileScope } from "./PolicyFileExportModal";
import { saveSetupFile } from "./setupFile";
import { SetupSectionList } from "./SetupSectionList";
import type { SetupSection } from "./types";

/**
 * @param scope The organisation or project exported from.
 * @param onClose Closes the dialog.
 */
export function SetupFileExportModal({ scope, onClose }: { scope: PolicyFileScope; onClose: () => void }) {
  const strings = useStrings();
  const run = useMutation();
  const [sections, setSections] = useState<SetupSection[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  // A section is chosen unless its box was cleared; an unavailable one is never chosen.
  const [cleared, setCleared] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false);
  const organisation = scope.kind === "organisation";
  const keys = (sections ?? []).filter((s) => s.available && !cleared[s.key]).map((s) => s.key);

  useLoadOnChange(async () => {
    try {
      setSections(organisation ? await setupFileApi.sectionsOrganization(scope.organizationId) : await setupFileApi.sectionsProject(scope.projectId));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [scope.kind, organisation ? scope.organizationId : scope.projectId, attempt]);

  /** Exports the chosen sections and saves the file; the dialog stays open when the request fails. */
  async function save() {
    setBusy(true);
    const ok = await run(
      async () => {
        const file = organisation
          ? await setupFileApi.exportOrganization(scope.organizationId, keys)
          : await setupFileApi.exportProject(scope.projectId, keys);
        saveSetupFile(file, organisation);
      },
      { success: "The setup file was exported.", failure: "Could not export the setup file." },
    );
    setBusy(false);
    if (ok) onClose();
  }

  return (
    <Modal title="Export setup" onClose={onClose}>
      <div className="stack">
        <FormActions onCancel={onClose} onSave={() => void save()} saveLabel="Export" saveDisabled={busy || keys.length === 0} />
        {failed && !sections && <LoadFailed
            message={strings.requestFailure.loadFailed("The sections of the setup file")} onRetry={() => { setFailed(false); setAttempt((n) => n + 1); }}
          />}
        {!sections && !failed && <Spinner />}
        {sections && (
          <FormGrid>
            <FormGridFull>
              {sections.length === 0 ? (
                <p className="text-muted">There are no sections to export.</p>
              ) : (
                <>
                  <FieldCaption label="Sections" help={GOVERNANCE_HELP.setupFileSections} />
                  <SetupSectionList
                    sections={sections} ariaLabel="Sections to export" checked={(key) => !cleared[key]}
                    onChange={(key, value) => setCleared((current) => ({ ...current, [key]: !value }))}
                  />
                </>
              )}
            </FormGridFull>
          </FormGrid>
        )}
      </div>
    </Modal>
  );
}
