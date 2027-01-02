/**
 * Module: hooks/useRecordRights
 *
 * What the reader may do to the record a page shows, so the page offers only that: no Edit without the right to edit, and
 * a padlock with the reason on a next step the reader may not make (docs/ux-style-guide.md, "Pattern: lifecycle track and
 * Promote" and "No permission, no item").
 *
 * Responsibilities:
 * - Load the rights of the record (`api/recordRights`), and again when `version` changes, because an edit can change the
 *   owner and with it the rights.
 * - Answer whether a right is held (`may`) and build the Promote move for a step that needs one (`promote`).
 *
 * Design decisions:
 * - Until the rights are known, and when they cannot be read, nothing that needs one is drawn: neither the control nor a
 *   padlock, whose reason would be a guess. A failed read is reported.
 * - The server checks every action again; this only decides what is offered.
 */
import { useState } from "react";

import { ApiError } from "../api/client";
import { recordOwner } from "../api/recordTables";
import { recordRightsApi, type RecordRightsApi } from "../api/recordRights";
import type { LifecyclePromote } from "../components/LifecycleTrack";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useLoadOnChange } from "./useLoadOnChange";

/** What a record page reads from the rights. */
export interface RecordRights {
  /** Whether the answer has arrived or could not be read. An editor whose whole drawing depends on a right waits for it, so
   * that it never opens read-only for a moment and ignores the first gesture. */
  known: boolean;
  /** Whether the reader holds the right; false while it is unknown. */
  may(right: string): boolean;
  /** `move` when the reader holds `right` or it is already blocked for a reason of its own, the padlock with its reason when
   * they do not hold it, nothing while that is unknown. */
  promote(right: string, label: string, move: LifecyclePromote): LifecyclePromote | undefined;
}

/**
 * @param owner The project the page is in, or the organisation for a record it owns opened from its own page.
 * @param artefactType The registered record type.
 * @param recordId The record, or `undefined` while it loads; no request is made then.
 * @param version A value that changes with the record (its row version or the time of its last change).
 * @param rightsApi The call (the live one by default); injectable for stories.
 */
export function useRecordRights(
  owner: { projectId?: string; organizationId?: string }, artefactType: string, recordId: string | undefined, version: string | number | undefined,
  rightsApi: RecordRightsApi = recordRightsApi,
): RecordRights {
  const strings = useStrings();
  const { showToast } = useToast();
  const { projectId, organizationId } = owner;
  const [loaded, setLoaded] = useState<{ recordId: string; rights: ReadonlySet<string> | null } | null>(null);

  useLoadOnChange(async () => {
    if (!(projectId || organizationId) || !recordId) return;
    try {
      const { rights } = await rightsApi.rights(recordOwner({ projectId, organizationId }), artefactType, recordId);
      setLoaded({ recordId, rights: new Set(rights) });
    } catch (err) {
      setLoaded({ recordId, rights: null });
      // A record that is missing or may not be opened is reported by the page's own load.
      if (err instanceof ApiError && err.status === 404) return;
      showToast(toErrorMessage(err, strings.recordRights.loadFailed), "error");
    }
  }, [projectId, organizationId, artefactType, recordId, version]);

  // Rights read for another record never answer for this one.
  const current = loaded !== null && loaded.recordId === recordId ? loaded : null;
  const held = current?.rights ?? null;
  return {
    known: current !== null,
    may: (right) => held?.has(right) ?? false,
    promote: (right, label, move) => {
      if (held === null) return undefined;
      return held.has(right) || move.blockedReason ? move : { to: move.to, blockedReason: strings.lifecycle.notPermitted(label) };
    },
  };
}
