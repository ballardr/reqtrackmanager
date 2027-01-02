/**
 * Module: hooks/useMayCreateRecord
 *
 * Whether the reader may create records of a type in a project or an organisation, so its list offers "New ..." only to them. It is the
 * answer the list's own import and a record's Copy row already use (`GET .../records/{type}/columns`, `can_copy`), so the three cannot disagree, and the address is shared with them when they ask together.
 *
 * Applies to a type that can be copied; a type that cannot always answers false.
 */
import { useEffect, useState } from "react";

import { recordOwner, recordTablesApi, type RecordTablesApi } from "../api/recordTables";

/**
 * The same answer for a caller that must tell "may not" from "not known yet".
 *
 * @returns `undefined` until the server has answered; false when it cannot be asked.
 */
export function useCreateAccess(
  owner: { projectId?: string; organizationId?: string }, artefactType: string, tables: RecordTablesApi = recordTablesApi,
): boolean | undefined {
  const { projectId, organizationId } = owner;
  const [allowed, setAllowed] = useState<boolean | undefined>(undefined);
  useEffect(() => {
    if (!projectId && !organizationId) return undefined;
    let active = true;
    tables.columns(recordOwner({ projectId, organizationId }), artefactType)
      .then((columns) => { if (active) setAllowed(columns.can_copy); })
      .catch(() => { if (active) setAllowed(false); });
    return () => { active = false; };
  }, [projectId, organizationId, artefactType, tables]);
  return allowed;
}

/**
 * @param owner The project, or the organisation for its own records.
 * @param artefactType The registered record type.
 * @param tables The calls (the live ones by default); injectable for stories.
 * @returns False until the server has said so, and when it cannot be asked.
 */
export function useMayCreateRecord(
  owner: { projectId?: string; organizationId?: string }, artefactType: string, tables: RecordTablesApi = recordTablesApi,
): boolean {
  return useCreateAccess(owner, artefactType, tables) ?? false;
}
