/**
 * Module: components/DuplicateGroupNamesNotice
 *
 * A warning above the organisation's group list when two or more groups share a name (they were created before names
 * had to be unique). It names the shared names and asks the administrator to rename one of each; nothing is renamed
 * for them. Draws nothing when there are none or the list cannot be read.
 *
 * `api` is injectable for stories.
 */
import { useState } from "react";

import { handlesApi, type HandlesApi } from "../api/handles";
import type { DuplicateGroupName } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { InlineMessage } from "./InlineMessage";

/**
 * @param organizationId The organisation whose groups are checked.
 * @param api The calls (the live ones by default).
 */
export function DuplicateGroupNamesNotice({ organizationId, api = handlesApi }: { organizationId: string; api?: HandlesApi }) {
  const strings = useStrings();
  const [duplicates, setDuplicates] = useState<DuplicateGroupName[]>([]);

  useLoadOnChange(async () => {
    try {
      setDuplicates(await api.duplicateGroupNames(organizationId));
    } catch {
      setDuplicates([]);
    }
  }, [api, organizationId]);

  if (duplicates.length === 0) return null;
  return (
    <InlineMessage tone="warning">
      <strong>{strings.handles.duplicateGroupsTitle}. </strong>
      {strings.handles.duplicateGroupsMessage(duplicates.map((d) => d.name).join(", "))}
    </InlineMessage>
  );
}
