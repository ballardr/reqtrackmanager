/**
 * Module: api/lifecycleParts
 *
 * Types and the call for the parts that move with a record (`routers/lifecycle_parts.py`): the elements and connections of
 * a diagram, read before the diagram is approved or withdrawn so one confirmation covers them all.
 *
 * Design decisions: the server decides which parts exist, which the caller may move and which are kept (`offered`), so no
 * screen repeats a rule; a record type is addressed only by its registered type string.
 */
import { api } from "./client";

/** What the preview is for: Approve lists the parts still in a working state, Withdraw the parts in force. */
export type PartsAction = "approve" | "withdraw";

/** One part in a preview. */
export interface LifecyclePart {
  artefact_type: string;
  id: string;
  code: string;
  title: string;
  state: string;
  state_label: string;
  /** The state the action moves it to, null when it cannot be moved. */
  target: string | null;
  target_label: string | null;
  /** Codes of the other live records that use the part. */
  used_by: string[];
  /** Why the caller may not move the part, else null. */
  blocked: string | null;
  /** Whether the action takes the part by default; a withdrawal keeps a part another live record uses. */
  offered: boolean;
}

/** A part named in a withdrawal. */
export interface PartRef {
  artefact_type: string;
  id: string;
}

/** The injectable call (stories pass a fake). */
export interface LifecyclePartsApi {
  get(projectId: string, artefactType: string, recordId: string, action: PartsAction): Promise<LifecyclePart[]>;
}

/** The live implementation of {@link LifecyclePartsApi}. */
export const lifecyclePartsApi: LifecyclePartsApi = {
  get: async (projectId, artefactType, recordId, action) => {
    const answer = await api.get<{ parts: LifecyclePart[] }>(
      `/api/v1/projects/${projectId}/artefacts/${encodeURIComponent(artefactType)}/${recordId}/lifecycle-parts?action=${action}`,
    );
    return answer.parts;
  },
};
