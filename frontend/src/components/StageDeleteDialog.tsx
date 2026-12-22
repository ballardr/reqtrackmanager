/**
 * Module: components/StageDeleteDialog
 *
 * The delete dialog for a project stage: `DeleteInUseDialog` preceded by the server's account of what the delete
 * would do (`GET /projects/{id}/stages/{stage_id}/usage`), so the counts of what moves and what is removed are read
 * before the replacement stage is chosen.
 *
 * Responsibilities:
 * - Load the usage preview and state it, one line per kind of content that moves or is removed.
 * - Disable the delete, with the server's reason, when a baseline or the project's only stage refuses it.
 * - Offer the other stages as the replacement; the delete itself is the caller's `onMove`.
 *
 * Design decisions: the dialog opens only once the preview has loaded, so the counts are never shown late; a preview
 * that fails to load still opens the dialog with the error in place of the counts (the delete is then decided by the
 * server's own checks).
 *
 * Dependencies: `api/client`, `DeleteInUseDialog`.
 */
import { useEffect, useState } from "react";

import { api } from "../api/client";
import type { StagePreview } from "../api/types";
import { toErrorMessage } from "../context/ToastContext";
import type { Strings } from "../i18n/strings";
import { useStrings } from "../context/TerminologyContext";
import { DeleteInUseDialog } from "./DeleteInUseDialog";
import { Modal } from "./Modal";
import { Spinner } from "./Spinner";

/**
 * The lines that state what deleting a stage does, for the counts the server returned.
 *
 * @param preview The server's account of what the stage holds.
 * @param text The administration strings, with the organisation's terminology applied.
 * @returns One line per kind of content that moves or is removed, or one line saying nothing targets the stage.
 */
export function stageUsageLines(preview: StagePreview, text: Strings["admin"]): string[] {
  const lines = [
    preview.requirements > 0 ? text.stageUsageRequirements(preview.requirements) : null,
    preview.change_request_proposals > 0 ? text.stageUsageProposals(preview.change_request_proposals) : null,
    preview.component_tracks > 0 ? text.stageUsageTracks(preview.component_tracks) : null,
    preview.status_schedule_rows > 0 ? text.stageUsageSchedule(preview.status_schedule_rows) : null,
  ].filter((line): line is string => line !== null);
  return lines.length > 0 ? lines : [text.stageUsageNothing];
}

/**
 * @param projectId The project the stage belongs to.
 * @param stage The stage being deleted.
 * @param others The stages a replacement can be chosen from.
 * @param onMove Deletes the stage, moving what targets it to the chosen stage; rejects with the server's message.
 * @param onClose Closes the dialog.
 */
export function StageDeleteDialog({
  projectId,
  stage,
  others,
  onMove,
  onClose,
}: {
  projectId: string;
  stage: { id: string; name: string };
  others: { id: string; name: string }[];
  onMove: (replacementId: string) => Promise<void>;
  onClose: () => void;
}) {
  const strings = useStrings();
  const [preview, setPreview] = useState<StagePreview | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api.get<StagePreview>(`/api/v1/projects/${projectId}/stages/${stage.id}/usage`).then(
      (row) => active && setPreview(row),
      (err) => active && setLoadError(toErrorMessage(err, strings.admin.stageUsageLoadFailed)),
    );
    return () => {
      active = false;
    };
  }, [projectId, stage.id, strings.admin.stageUsageLoadFailed]);

  if (preview === null && loadError === null) {
    return (
      <Modal title={strings.admin.deleteInUseTitle(stage.name)} onClose={onClose}>
        <Spinner />
      </Modal>
    );
  }
  return (
    <DeleteInUseDialog
      title={strings.admin.deleteInUseTitle(stage.name)}
      summary={strings.admin.deleteStageReassignSummary}
      details={preview ? stageUsageLines(preview, strings.admin) : [loadError ?? strings.admin.stageUsageLoadFailed]}
      moveBlockedReason={preview && !preview.can_delete ? (preview.delete_blocked_reason ?? undefined) : undefined}
      candidates={others.map((other) => ({ id: other.id, label: other.name }))}
      onMove={(replacementId) => onMove(replacementId)}
      onClose={onClose}
    />
  );
}
