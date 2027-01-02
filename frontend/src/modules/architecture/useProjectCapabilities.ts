/**
 * Module: modules/architecture/useProjectCapabilities
 *
 * What the reader may do in the project's architecture beyond a single record (`GET .../capabilities`), for the controls
 * that belong to no record: managing types, importing an architecture file and taking a baseline.
 *
 * Until the server has answered, and when it cannot, nothing is allowed, so a control never appears and then disappears.
 */
import { useEffect, useState } from "react";

import { capabilitiesApi, type ProjectCapabilities } from "./api";

const NONE: ProjectCapabilities = { manage_types: false, import_file: false, baseline_types: [] };

/**
 * @param projectId The project, or empty while the address is read.
 * @returns The reader's capabilities; none until they are known.
 */
export function useProjectCapabilities(projectId: string): ProjectCapabilities {
  const [found, setFound] = useState<ProjectCapabilities>(NONE);
  useEffect(() => {
    if (!projectId) return undefined;
    let live = true;
    capabilitiesApi.get(projectId).then((c) => { if (live) setFound(c); }).catch(() => { if (live) setFound(NONE); });
    return () => { live = false; };
  }, [projectId]);
  return found;
}
