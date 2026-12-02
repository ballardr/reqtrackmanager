/**
 * Module: components/RecordFilterFields
 *
 * The checkboxes of the named filters modules offer every record list ("Orphans only"), drawn in a list's
 * `FilterPanel` by `TagFilterField`. The server says which filters a project's list of a type offers; core names none
 * of them, and a project with no module offering one draws nothing.
 *
 * A filter named in the address that the list does not offer is removed from it, since the server refuses a list read
 * naming one.
 *
 * Dependencies: `api/recordExtensions`, `FilterPanel`.
 */
import { useEffect, useState } from "react";

import { recordExtensionsApi, type RecordExtensionsApi, type RecordFilterInfo } from "../api/recordExtensions";
import type { TagFilterState } from "../hooks/useTagFilter";
import { useLatest } from "../hooks/useLatest";
import { FilterCheckbox } from "./FilterPanel";

/**
 * @param projectId The project the list is opened in.
 * @param artefactType The listed record type, or every type of a list that shows several.
 * @param filter The list's filter state (`useTagFilter`).
 * @param api Injectable calls (stories pass a fake).
 */
export function RecordFilterFields({
  projectId, artefactType, filter, api = recordExtensionsApi,
}: { projectId: string; artefactType: string | string[]; filter: TagFilterState; api?: RecordExtensionsApi }) {
  const typesKey = [artefactType].flat().join(",");
  const [offered, setOffered] = useState<RecordFilterInfo[]>([]);
  const latest = useLatest(filter);

  useEffect(() => {
    let active = true;
    if (typesKey === "") return;
    // A type that is switched off answers with an error; the filters of the others are still offered.
    Promise.allSettled(typesKey.split(",").map((type) => api.get(projectId, type, [])))
      .then((settled) => {
        const answers = settled.flatMap((one) => (one.status === "fulfilled" ? [one.value] : []));
        // With no answer at all the filters in the address are left alone: a failed read is not a filter that is gone.
        if (!active || answers.length === 0) return;
        const found = [...new Map(answers.flatMap((a) => a.filters).map((f) => [f.key, f])).values()];
        setOffered(found);
        const chosen = latest.current?.recordFilters ?? [];
        const keys = new Set(found.map((f) => f.key));
        if (chosen.some((key) => !keys.has(key))) latest.current?.setRecordFilters(chosen.filter((key) => keys.has(key)));
      });
    return () => {
      active = false;
    };
  }, [api, projectId, typesKey, latest]);

  return (
    <>
      {offered.map((one) => (
        <FilterCheckbox
          key={one.key} label={one.label} help={one.description} checked={filter.recordFilters.includes(one.key)}
          onChange={(checked) => filter.setRecordFilters(
            checked ? [...filter.recordFilters, one.key] : filter.recordFilters.filter((key) => key !== one.key),
          )}
        />
      ))}
    </>
  );
}
