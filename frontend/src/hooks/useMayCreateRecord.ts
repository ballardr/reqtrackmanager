/**
 * Module: hooks/useMayCreateRecord
 *
 * Whether the reader may create records of a type in a project, so its list offers "New ..." only to them. It is the
 * answer the list's own import and a record's Copy row already use (`GET /projects/{id}/records/{type}/columns`,
 * `can_copy`), so the three cannot disagree, and the address is shared with them when they ask together.
 *
 * Applies to a type that can be copied; a type that cannot always answers false.
 */
import { useEffect, useState } from "react";

import { recordOwner, recordTablesApi, type RecordTablesApi } from "../api/recordTables";

/**
 * @param projectId The project.
 * @param artefactType The registered record type.
 * @param tables The calls (the live ones by default); injectable for stories.
 * @returns False until the server has said so, and when it cannot be asked.
 */
export function useMayCreateRecord(projectId: string, artefactType: string, tables: RecordTablesApi = recordTablesApi): boolean {
  const [allowed, setAllowed] = useState(false);
  useEffect(() => {
    if (!projectId) return undefined;
    let active = true;
    tables.columns(recordOwner({ projectId }), artefactType)
      .then((columns) => { if (active) setAllowed(columns.can_copy); })
      .catch(() => { if (active) setAllowed(false); });
    return () => { active = false; };
  }, [projectId, artefactType, tables]);
  return allowed;
}
