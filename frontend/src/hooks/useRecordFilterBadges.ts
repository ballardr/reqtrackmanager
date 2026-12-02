/**
 * Module: hooks/useRecordFilterBadges
 *
 * Which of the named list filters modules offer ("Orphans only") one record matches, for the badge its page shows.
 * Read from the generic record extensions and again whenever the relations between records change. A failed read shows
 * no badge.
 *
 * Dependencies: `api/recordExtensions`, `api/recordChanges`.
 */
import { useEffect, useState } from "react";

import { useRecordRelationsVersion } from "../api/recordChanges";
import type { RecordExtensionsApi, RecordFilterInfo } from "../api/recordExtensions";

const NONE: RecordFilterInfo[] = [];

/**
 * @param projectId The record's project.
 * @param artefactType The record's type.
 * @param artefactId The record.
 * @param api The extension calls.
 * @returns The filters the record matches.
 */
export function useRecordFilterBadges(
  projectId: string, artefactType: string, artefactId: string, api: RecordExtensionsApi,
): RecordFilterInfo[] {
  const version = useRecordRelationsVersion();
  const key = `${projectId}/${artefactType}/${artefactId}`;
  const [answer, setAnswer] = useState<{ key: string; filters: RecordFilterInfo[] }>({ key: "", filters: NONE });

  useEffect(() => {
    let active = true;
    api.get(projectId, artefactType, [artefactId])
      .then((found) => {
        if (!active) return;
        const flags = new Set(found.rows[artefactId]?.flags ?? []);
        setAnswer({ key, filters: found.filters.filter((filter) => flags.has(filter.key)) });
      })
      .catch(() => active && setAnswer({ key, filters: NONE }));
    return () => {
      active = false;
    };
  }, [api, projectId, artefactType, artefactId, key, version]);

  return answer.key === key ? answer.filters : NONE;
}
