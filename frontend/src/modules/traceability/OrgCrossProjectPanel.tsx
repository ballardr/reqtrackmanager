/**
 * Module: modules/traceability/OrgCrossProjectPanel
 *
 * The Cross-project traceability section of Organisation Administration: whether traceability status screens count the
 * links into parent and child projects that the person looking can open, or every such link for everyone.
 *
 * Responsibilities:
 * - Read and save the organisation's choice (`crossProjectApi`) as one settings group with a single Save.
 *
 * Design decisions: the choice is a closed vocabulary drawn through its label map; what each option shows a person, and
 * that checks count every link either way, is in the field's `(?)` help, not in the layout.
 *
 * Dependencies: `crossProjectApi`, `SettingsForm`, `LabeledSelect`.
 */
import { useCallback, useState } from "react";

import { LabeledSelect } from "../../components/LabeledSelect";
import { LoadFailed } from "../../components/LoadFailed";
import { SettingsForm } from "../../components/SettingsForm";
import { Spinner } from "../../components/Spinner";
import { useStrings } from "../../context/TerminologyContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { crossProjectApi } from "./api";
import { GOVERNANCE_HELP } from "./help";
import { CROSS_PROJECT_COUNTING_LABEL, type CrossProjectCounting } from "./types";

const COUNTING_OPTIONS = (Object.keys(CROSS_PROJECT_COUNTING_LABEL) as CrossProjectCounting[]).map((counting) => ({
  value: counting,
  label: CROSS_PROJECT_COUNTING_LABEL[counting],
}));

/**
 * @param orgId The organisation whose choice is edited.
 */
export function OrgCrossProjectPanel({ orgId }: { orgId: string }) {
  const strings = useStrings();
  const [saved, setSaved] = useState<CrossProjectCounting | null>(null);
  const [counting, setCounting] = useState<CrossProjectCounting>("viewer");
  const [failed, setFailed] = useState(false);

  const load = useCallback(async () => {
    try {
      const loaded = await crossProjectApi.get(orgId);
      setSaved(loaded.counting);
      setCounting(loaded.counting);
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [orgId]);
  useLoadOnChange(load, [orgId]);

  if (failed && !saved) {
    return <LoadFailed message={strings.requestFailure.loadFailed("The cross-project setting")} onRetry={() => { setFailed(false); void load(); }} />;
  }
  if (!saved) return <Spinner />;

  async function save() {
    const updated = await crossProjectApi.set(orgId, counting);
    setSaved(updated.counting);
    setCounting(updated.counting);
  }

  return (
    <SettingsForm dirty={counting !== saved} onSave={save} successMessage="The cross-project setting is saved.">
      <LabeledSelect
        label="Links counted on status screens" help={GOVERNANCE_HELP.crossProjectCounting} placeholder={null}
        value={counting} onChange={(value) => setCounting(value as CrossProjectCounting)} options={COUNTING_OPTIONS} autoWidth
      />
    </SettingsForm>
  );
}
