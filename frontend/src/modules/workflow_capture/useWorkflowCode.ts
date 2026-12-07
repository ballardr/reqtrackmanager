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
