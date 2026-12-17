/**
 * Module: modules/workflow_capture/useWorkflowCode
 *
 * A workflow's or step's code as text, for a title, a menu name or a message. A table cell uses `ScopedRecordCode`.
 *
 * Design decisions: one formatter for both owners. An organisation's record is qualified by the organisation's code and
 * a project's follows the platform's project-code rule.
 *
 * Dependencies: `useRecordCode`, `useOrganizationCode`.
 */
import { useCallback } from "react";

import { useOrganizationCode } from "../../hooks/useOrganizationCode";
import { useRecordCode } from "../../hooks/useRecordCode";

/**
 * @param organizationId The organisation that owns the records, or null/undefined for a project's.
 * @returns A formatter from a stored code (`STP-001`) to the code the viewer sees.
 */
export function useWorkflowCode(organizationId: string | null | undefined): (uniqueCode: string) => string {
  const owner = useOrganizationCode(organizationId);
  const { code } = useRecordCode();
  return useCallback((uniqueCode: string) => code(uniqueCode, owner), [code, owner]);
}

/** A code named from outside its own record: which owner it belongs to decides how it is qualified. */
export interface OwnedCode {
  unique_code: string | null;
  organization_id: string | null;
  from_project_code?: string | null;
}

/**
 * For records of several owners in one list, such as the workflows a step may call.
 *
 * @param records The records to be named; any organisation record among them belongs to the same organisation.
 * @returns A formatter from a record to the code the viewer sees.
 */
export function useOwnedCodes(records: readonly OwnedCode[]): (record: OwnedCode) => string {
  const organization = useOrganizationCode(records.find((r) => r.organization_id)?.organization_id);
  const { code } = useRecordCode();
  return useCallback(
    (record: OwnedCode) => code(record.unique_code ?? "", record.organization_id ? organization : record.from_project_code),
    [code, organization],
  );
}
