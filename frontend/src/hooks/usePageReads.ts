/**
 * Module: hooks/usePageReads
 *
 * Starts the combined reads of a page (`api/pageReads`) just before the page's components ask for their data.
 *
 * Responsibilities: one read for the application shell when a person is signed in, one each time a project is opened, and
 * one for each record page opened, each with the addresses the installed modules add.
 *
 * Design decisions: a layout effect. React runs every layout effect of a render before any of its ordinary effects, which
 * is where components load data, so the combined read is registered first wherever in the tree the hook is called.
 *
 * Dependencies: `api/client` (`startCombinedRead`), `modules/registry`.
 */
import { useLayoutEffect } from "react";

import { startCombinedRead } from "../api/client";
import { projectShellRead, recordPageRead, shellRead, type PageRead } from "../api/pageReads";
import { installedModules } from "../modules/registry";

function start(read: PageRead): void {
  startCombinedRead(read.path, read.expected);
}

/**
 * @param userId The signed-in person, or null while nobody is (nothing is read then).
 * @param projectId The project whose page is open, or null outside a project.
 */
export function useShellReads(userId: string | null, projectId: string | null): void {
  useLayoutEffect(() => {
    if (userId) start(shellRead(installedModules.flatMap((module) => module.shellReads ?? [])));
  }, [userId]);
  useLayoutEffect(() => {
    if (userId && projectId) start(projectShellRead(projectId));
  }, [userId, projectId]);
}

/** @param record The record a detail page shows, or undefined for a page that is not about one record of a project. */
export function useRecordPageRead(record: { projectId: string; artefactType: string; artefactId: string } | undefined): void {
  const { projectId, artefactType, artefactId } = record ?? {};
  useLayoutEffect(() => {
    if (!projectId || !artefactType || !artefactId) return;
    const shown = { projectId, artefactType, artefactId };
    start(recordPageRead(shown, installedModules.flatMap((module) => module.recordPageReads?.(shown) ?? [])));
  }, [projectId, artefactType, artefactId]);
}
