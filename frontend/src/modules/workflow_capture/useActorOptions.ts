/**
 * Module: modules/workflow_capture/useActorOptions
 *
 * Loads the records that can be named as a lane's actor.
 *
 * Design decisions:
 * - The choices do not depend on the lane, so a table of lanes loads them once and hands them to every `ActorSelect`.
 * - The server refuses any record that is not offered, so the list is only a convenience for choosing.
 *
 * External dependencies: the module's API.
 */
import { useEffect, useState } from "react";

import { toErrorMessage } from "../../context/ToastContext";
import type { WorkflowApi, WorkflowScope } from "./api";
import type { LaneActor } from "./types";

/** The records a lane's actor can be, as loaded by `useActorOptions`: `records` is `null` until they arrive. */
export interface ActorOptions {
  records: LaneActor[] | null;
  error: string | null;
}

/**
 * Loads the records that can be named as a lane's actor, once for as many `ActorSelect`s as the caller draws.
 *
 * @param enabled Whether to load; a caller that is handed options passes false.
 * @returns The records (null until loaded) and the failure message, if any.
 */
export function useActorOptions(client: WorkflowApi, scope: WorkflowScope, workflowId: string, enabled = true): ActorOptions {
  const [records, setRecords] = useState<LaneActor[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!enabled) return undefined;
    let live = true;
    client.actorOptions(scope, workflowId)
      .then((found) => {
        if (!live) return;
        setRecords(found.records);
        setError(null);
      })
      .catch((err) => {
        if (live) setError(toErrorMessage(err, "The records that can be named could not be loaded."));
      });
    return () => { live = false; };
  }, [client, scope, workflowId, enabled]);
  return { records, error };
}
