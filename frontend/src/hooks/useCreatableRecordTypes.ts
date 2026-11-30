/**
 * Module: hooks/useCreatableRecordTypes
 *
 * Which record types a person may create and link from a record's Links panel: each type reached by a link type
 * from the page's record (the server's link options, already filtered by restriction, enabled modules and what the
 * caller may link) that the owning module can create (`modules/linkedRecordCreators`) and that the server says the
 * caller may create (`can_create` on the option's record type). An empty list means the panel offers no create
 * choice. The leading relationship is the page record module's preferred one (`preferredLinkPhrases`), else a
 * specific link type; the symmetric "Related to" leads only when it is the only one.
 */
import { useEffect, useMemo, useState } from "react";

import type { ArtefactLinksApi, ArtefactLinkTypeOption } from "../api/artefactLinks";
import { applyTerminology } from "../i18n/terminology";
import { getLinkedRecordCreator, getPreferredLinkPhrase } from "../modules/linkedRecordCreators";
import { useTerminology } from "./useTerminology";

const NONE: CreatableRecordType[] = [];

/** A record type that can be created from the panel, with the relationships that reach it (the default first). */
export interface CreatableRecordType {
  type: string;
  label: string;
  options: ArtefactLinkTypeOption[];
}

/** The creatable record types and the relationships that reach each, from the page record's link options, the one to
 * use first leading: the page record's owner's preferred relationship (`preferredLinkPhrases`), else a specific one,
 * and the generic symmetric "Related to" only when it is all there is. */
function creatableTypes(
  options: ArtefactLinkTypeOption[], artefactType: string, terminology: Record<string, string>,
): CreatableRecordType[] {
  const byType = new Map<string, ArtefactLinkTypeOption[]>();
  for (const option of options) {
    for (const other of option.other_types) {
      if (other.can_create && getLinkedRecordCreator(other.type)) byType.set(other.type, [...(byType.get(other.type) ?? []), option]);
    }
  }
  const generic = (o: ArtefactLinkTypeOption) => o.forward_name === "Related to" && o.reverse_name === "Related to";
  return [...byType].map(([type, reaching]) => {
    const preferred = getPreferredLinkPhrase(artefactType, type);
    const rank = (o: ArtefactLinkTypeOption) => (o.phrase === preferred ? 0 : generic(o) ? 2 : 1);
    return { type, label: applyTerminology(getLinkedRecordCreator(type)!.label, terminology), options: [...reaching].sort((a, b) => rank(a) - rank(b)) };
  }).sort((a, b) => a.label.localeCompare(b.label));
}

/**
 * The record types the caller may create and link from the page's record.
 *
 * @param projectId The project of the page's record.
 * @param artefactType The page record's registered artefact type.
 * @param artefactId The page record's id.
 * @param api The links API (injectable for stories and tests).
 * @param enabled False when the panel will not offer creating (links need a change request, or the caller cannot link);
 *   nothing is loaded then.
 * @returns The creatable types; empty while loading, when none exists or when `enabled` is false.
 */
export function useCreatableRecordTypes(
  projectId: string, artefactType: string, artefactId: string, api: ArtefactLinksApi, enabled: boolean,
): CreatableRecordType[] {
  const terminology = useTerminology();
  const [options, setOptions] = useState<ArtefactLinkTypeOption[]>([]);
  useEffect(() => {
    if (!enabled) return;
    let live = true;
    api.options(projectId, artefactType, artefactId)
      .then((rows) => { if (live) setOptions(rows); })
      .catch(() => { if (live) setOptions([]); });
    return () => { live = false; };
  }, [api, projectId, artefactType, artefactId, enabled]);

  return useMemo(
    () => (enabled ? creatableTypes(options, artefactType, terminology) : NONE), [enabled, options, artefactType, terminology],
  );
}
