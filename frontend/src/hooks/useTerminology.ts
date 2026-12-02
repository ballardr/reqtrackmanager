/**
 * Module: hooks/useTerminology
 *
 * The current project's terminology overrides (C-C-03), for a name held outside `strings.ts` that embeds a `{token}`
 * and is resolved with `applyTerminology`.
 */
import { useContext } from "react";

import { ProjectContext } from "../context/ProjectContextValue";

/** @returns The overrides by term; empty outside a project. */
export function useTerminology(): Record<string, string> {
  return useContext(ProjectContext).terminology;
}
