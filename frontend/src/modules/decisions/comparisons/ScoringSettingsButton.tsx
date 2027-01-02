/**
 * Module: modules/decisions/comparisons/ScoringSettingsButton
 *
 * The gear that opens a comparison's scoring settings, with their save, for the Matrix and the Weights tab.
 *
 * External dependencies: `ScoringSettingsDialog`, `partsApi`.
 */
import { Settings } from "lucide-react";
import { useState } from "react";

import { ToggleButton } from "../../../components/ToggleButton";
import { updateScoring } from "./partsApi";
import { ScoringSettingsDialog } from "./ScoringSettingsDialog";
import type { Comparison } from "./types";
import { usePartsWrite } from "./usePartsWrite";

/**
 * @param projectId The comparison's project.
 * @param comparison The comparison.
 * @param onChanged Called after a save.
 */
export function ScoringSettingsButton({ projectId, comparison, onChanged }: {
  projectId: string; comparison: Comparison; onChanged: () => void;
}) {
  const write = usePartsWrite(onChanged);
  const [open, setOpen] = useState(false);
  const close = () => { setOpen(false); write.clear(); };
  return (
    <>
      <ToggleButton label="Scoring settings" help="The scale, where the weights come from and who scores." onClick={() => setOpen(true)}><Settings /></ToggleButton>
      {open && (
        <ScoringSettingsDialog
          comparison={comparison} error={write.error} question={write.question} onClose={close} onDismiss={write.clear}
          onSave={async (values) => {
            if (await write.submit(() => updateScoring(projectId, comparison.id, comparison.row_version, values), "Scoring settings updated.")) close();
          }}
        />
      )}
    </>
  );
}
