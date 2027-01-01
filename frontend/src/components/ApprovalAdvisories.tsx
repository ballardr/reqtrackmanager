/**
 * Module: components/ApprovalAdvisories
 *
 * What an approver should know before approving a record (for example that a linked comparison has not been approved), as a
 * notice inside the approval dialog (`GET .../artefacts/{type}/{id}/approval-advisories`).
 *
 * Responsibilities: read the advisories when the dialog opens and list them. Nothing is drawn while they load or when there are
 * none.
 *
 * Design decisions:
 * - An advisory never stops an approval, so the dialog's confirm button does not wait for this read.
 * - A failed read says so, because an approver would take silence for "nothing to report".
 * - The text comes from the server, which leaves out a record the person may not open.
 *
 * Dependencies: `api/artefactLinks`, `Notice`.
 */
import { useState } from "react";

import { getApprovalAdvisories, type ApprovalAdvisory } from "../api/artefactLinks";
import { useStrings } from "../context/TerminologyContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { Notice } from "./Notice";

/**
 * @param projectId The project the record is shown in.
 * @param artefactType The registered record type.
 * @param recordId The record about to be approved.
 * @param load Reads the advisories (the live call by default); injectable for stories.
 */
export function ApprovalAdvisories({ projectId, artefactType, recordId, load = getApprovalAdvisories }: {
  projectId: string;
  artefactType: string;
  recordId: string;
  load?: typeof getApprovalAdvisories;
}) {
  const strings = useStrings();
  const [found, setFound] = useState<ApprovalAdvisory[] | "failed">([]);

  useLoadOnChange(async () => {
    try {
      setFound(await load(projectId, artefactType, recordId));
    } catch {
      setFound("failed");
    }
  }, [projectId, artefactType, recordId]);

  if (found === "failed") return <Notice label={strings.approvalAdvisories.label}>{strings.approvalAdvisories.loadFailed}</Notice>;
  if (found.length === 0) return null;
  return (
    <Notice tone="warning" title={strings.approvalAdvisories.label} label={strings.approvalAdvisories.label}>
      <ul>
        {found.map((advisory) => <li key={`${advisory.code}:${advisory.record_id ?? ""}`}>{advisory.text}</li>)}
      </ul>
    </Notice>
  );
}
